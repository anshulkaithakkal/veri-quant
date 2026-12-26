"""Read a report from a Word file, and write a copy of it with comments.

The words become the same kind of text as a Markdown memo, and every character keeps a link to its
place in the file. So a finding about "$5 million" can be put back on exactly these words.
"""

import copy
import io
import re
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from veriquant.memo import read_memo
from veriquant.source import decode

TEXT_MEMOS = (".txt", ".md")
MEMO_TYPES = (*TEXT_MEMOS, ".docx")
MAX_UNPACKED = 100_000_000  # bytes; a small file can unpack to a huge one
AUTHOR = "VeriQuant"


@dataclass(frozen=True)
class Document:
    """A report as text."""

    text: str
    places: Mapping[int, str] = field(default_factory=dict)  # in Word: line 5 is "Paragraph 3"
    unread: tuple[str, ...] = ()  # parts with numbers that were not read: "the footnotes"


@dataclass(frozen=True)
class Comment:
    start: int  # the words it is about, as positions in `Document.text`
    end: int
    text: str


def refuse_other_types(path: Path) -> None:
    if path.suffix.lower() not in MEMO_TYPES:
        raise ValueError(f"{path}: a memo must be one of {', '.join(MEMO_TYPES)}")


def read_document(data: bytes, path: Path) -> Document:
    refuse_other_types(path)
    if path.suffix.lower() != ".docx":
        return Document(decode(data, path))
    file = _open(data, path)
    parts = list(_parts(file))
    text, places = "", {}
    for part in parts:
        text += part.before
        for number in range(part.text.count("\n") + 1):
            places[text.count("\n") + 1 + number] = part.place
        text += part.text
    return Document(text + "\n", places, tuple(_unread(file)))


def with_comments(data: bytes, path: Path, summary: str, comments: Sequence[Comment]) -> bytes:
    """A copy of a Word file with the comments in it. Its words stay as they are."""
    file = _open(data, path)
    before = [part.text for part in _parts(file)]
    at, summed = 0, False
    for part in list(_parts(file)):
        at += len(part.before)
        for comment in comments:
            start, end = comment.start - at, comment.end - at
            if 0 <= start < end <= len(part.text):
                _comment(file, part.paragraphs, part.text, start, end, comment.text)
        if not summed and part.text.strip():
            _comment(file, part.paragraphs, part.text, 0, len(part.text), summary)
            summed = True
        at += len(part.text)
    if [part.text for part in _parts(file)] != before:
        raise RuntimeError("the words of the report changed while the comments were added")
    written = io.BytesIO()
    file.save(written)
    return written.getvalue()


# --- the parts of a file ------------------------------------------------------


@dataclass(frozen=True)
class _Part:
    """A paragraph or a table cell."""

    before: str  # what stands between it and the part before: "\n\n## "
    text: str
    place: str
    paragraphs: tuple[Any, ...]


def _open(data: bytes, path: Path) -> Any:
    from docx import Document as open_word
    from docx.opc.exceptions import PackageNotFoundError
    from lxml.etree import XMLSyntaxError

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            if sum(item.file_size for item in packed.infolist()) > MAX_UNPACKED:
                raise ValueError(f"{path} is too large")
        file = open_word(io.BytesIO(data))
    except (zipfile.BadZipFile, PackageNotFoundError, XMLSyntaxError, KeyError, OSError) as error:
        raise ValueError(f"{path} cannot be read as a Word file: {error}") from error
    if file.element.body.xpath(".//w:ins | .//w:del | .//w:moveFrom | .//w:moveTo"):
        raise ValueError(
            f"{path} has tracked changes, so it is unclear which numbers count: accept or reject "
            "them all in Word, save it, and try again"
        )
    return file


def _parts(file: Any) -> Iterator[_Part]:
    """The paragraphs and table cells in reading order, written as Markdown."""
    from docx.text.paragraph import Paragraph

    paragraphs = tables = 0
    gap, listed = "", False
    for element in _blocks(file.element.body):
        if _is(element, "tbl"):
            tables += 1
            yield from _cells(element, tables, gap)
            gap, listed = "\n\n", False
            continue
        text = _text(element)
        if not text.strip():
            continue
        paragraphs += 1
        style = (Paragraph(element, file).style or file.styles["Normal"]).name or ""
        mark = ""
        if heading := re.match(r"Heading (\d)", style):
            mark = f"{'#' * int(heading[1])} "
        elif style == "Title":
            mark = "# "
        elif element.xpath("./w:pPr/w:numPr") or style.startswith("List"):
            mark = "- "
        if listed and mark == "- ":
            gap = "\n"  # one list
        yield _Part(gap + mark, text, f"Paragraph {paragraphs}", (element,))
        gap, listed = "\n\n", mark == "- "


def _blocks(parent: Any) -> Iterator[Any]:
    """Paragraphs and tables, also those inside a content control."""
    for child in parent:
        if _is(child, "p") or _is(child, "tbl"):
            yield child
        elif _is(child, "sdt"):
            for content in child.xpath("./w:sdtContent"):
                yield from _blocks(content)


def _cells(table: Any, count: int, gap: str) -> Iterator[_Part]:
    rows = [
        [(cell, _width(cell)) for cell in row.xpath("./w:tc | ./w:sdt/w:sdtContent/w:tc")]
        for row in table.xpath("./w:tr | ./w:sdt/w:sdtContent/w:tr")
    ]
    columns = max((sum(width for _, width in row) for row in rows), default=0)
    before = gap
    for number, row in enumerate(rows, 1):
        before += "| "
        used = 0
        for cell, width in row:
            inside = tuple(cell.xpath(".//w:p[not(ancestor::w:txbxContent)]"))
            text = " ".join(_text(paragraph) for paragraph in inside)
            yield _Part(before, text, f"Table {count}, row {number}", inside)
            before = " | " * width  # a merged cell counts for all of its columns
            used += width
        before = (before + "| " * (columns - used)).rstrip(" ") + "\n"
        if number == 1:
            before += "|" + "---|" * columns + "\n"
    if rows:
        yield _Part(" |", "", f"Table {count}, row {len(rows)}", ())


def _width(cell: Any) -> int:
    span = cell.xpath("./w:tcPr/w:gridSpan/@w:val")
    return int(span[0]) if span else 1


def _is(element: Any, name: str) -> bool:
    return isinstance(element.tag, str) and element.tag.endswith(f"}}{name}")


# --- characters ---------------------------------------------------------------

_SPACES = ("tab", "br", "cr")


def _pieces(paragraph: Any) -> Iterator[tuple[Any, Any, str]]:
    """The run, its element and the text for everything a reader sees in a paragraph."""
    for run in paragraph.xpath(".//w:r[not(ancestor::w:txbxContent)]"):
        if next((up for up in run.iterancestors() if _is(up, "p")), None) is not paragraph:
            continue
        for child in run:
            if _is(child, "t"):
                yield run, child, (child.text or "").replace("\n", " ").replace("|", "/")
            elif any(_is(child, name) for name in _SPACES):
                yield run, child, " "
            elif _is(child, "noBreakHyphen"):
                yield run, child, "-"


def _text(paragraph: Any) -> str:
    return "".join(text for _, _, text in _pieces(paragraph))


def _comment(
    file: Any, paragraphs: Iterable[Any], whole: str, start: int, end: int, text: str
) -> None:
    """Put a comment on `whole[start:end]`, which lies in one of the paragraphs."""
    from docx.text.run import Run

    at = 0
    for paragraph in paragraphs:
        length = len(_text(paragraph))
        first, last = max(start - at, 0), min(end - at, length)
        if first < last:
            _cut(paragraph, first)
            _cut(paragraph, last)
            runs, here = [], 0
            for run, _, piece in _pieces(paragraph):
                if here < last and here + len(piece) > first and run not in runs:
                    runs.append(run)
                here += len(piece)
            marked = [Run(run, file) for run in runs]
            file.add_comment(marked, text=text, author=AUTHOR, initials="VQ")
            return
        at += length + 1  # the space between two paragraphs of a cell


def _cut(paragraph: Any, at: int) -> None:
    """Divide the run at a position, so that a comment can begin or end there."""
    here = 0
    for run, child, piece in list(_pieces(paragraph)):
        if here < at < here + len(piece):
            seen = [part for part in run if not _is(part, "rPr")]
            if seen != [child] or not _is(child, "t"):
                return  # a run with more than text stays whole, and so does its comment
            second = copy.deepcopy(run)
            words = child.text
            _write(child, words[: at - here])
            _write(next(part for part in second if _is(part, "t")), words[at - here :])
            run.addnext(second)
            return
        here += len(piece)


def _write(element: Any, text: str) -> None:
    element.text = text
    element.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


# --- what is not read ---------------------------------------------------------

_OTHER_PARTS = {
    "header": "a page header",
    "footer": "a page footer",
    "footnotes": "the footnotes",
    "endnotes": "the endnotes",
    "chart": "a chart",
    "diagrams/data": "a diagram",
}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_NUMBER_TAGS = (f"{_W}t", "{http://schemas.openxmlformats.org/drawingml/2006/main}t")


_FORMULA_TEXT = "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"


def _unread(file: Any) -> Iterator[str]:
    """The parts of a file that hold figures and that this module does not read."""
    from lxml import etree

    found: dict[str, None] = {}
    boxes = file.element.body.xpath(".//w:txbxContent//w:t")
    if _has_figures(" ".join(box.text or "" for box in boxes)):
        found["a text box"] = None
    formulas = file.element.body.iter(_FORMULA_TEXT)
    if any(re.search(r"\d", formula.text or "") for formula in formulas):
        found["a formula"] = None
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    for part in file.part.package.iter_parts():
        name = str(part.partname).removeprefix("/word/")
        what = next((said for start, said in _OTHER_PARTS.items() if name.startswith(start)), None)
        if what is None and re.match(r"charts/chart\d*\.xml", name):
            what = "a chart"
        if what is None or not name.endswith(".xml"):
            continue
        if what == "a chart":
            found[what] = None  # its figures are the points that it draws
            continue
        root = etree.fromstring(part.blob, parser)
        words = [
            node.text or ""
            for node in root.iter(*_NUMBER_TAGS)
            if not any(up.tag == f"{_W}fldSimple" for up in node.iterancestors())
        ]
        if what.startswith("a page"):
            words = [word for word in words if not re.fullmatch(r"\s*\d{1,4}\s*", word)]  # page 3
        if _has_figures(" ".join(words)):
            found[what] = None
    yield from found


def _has_figures(text: str) -> bool:
    return bool(read_memo(text).checked)
