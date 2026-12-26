"""All the sources of one check, and a short address for every figure in them.

A table cell is "A5.2": source A, row 5, column 2. A figure in a text file is "B12.1": source
B, line 12, first figure. The model points at addresses and never copies a value, so a
figure it relies on is always one that code read from the file.
"""

import hashlib
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from pathlib import Path

from veriquant.excel import EXCEL_TYPES
from veriquant.memo import MemoNumber, read_memo
from veriquant.source import SCALES, Cell, Place, Source, decode, read_sheets, read_source
from veriquant.units import SCALE_NAMES, Kind, Unit, scale_in

TEXT_TYPES = (".txt", ".md")
TABLE_TYPES = (".csv", *EXCEL_TYPES)
MAX_SOURCES = 26  # one letter each


@dataclass(frozen=True)
class TextSource:
    """Prose, or tables inside prose."""

    name: str
    path: str
    sha256: str
    lines: tuple[str, ...]
    figures: tuple[Place, ...]  # only those with a value, in reading order

    @property
    def scale_name(self) -> str | None:
        """The unit all of its figures share, for the JSON output. Prose states its own."""
        return None

    def at(self, row: int, column: int) -> Place | None:
        return next((f for f in self.figures if (f.row, f.column) == (row, column)), None)

    def places(self) -> Iterator[Place]:
        yield from self.figures

    def render(self, letter: str) -> str:
        """Every line with its figures listed after it: "B12 Sales rose 5%. {.1 = 5%}"."""
        by_line: dict[int, list[Place]] = {}
        for figure in self.figures:
            by_line.setdefault(figure.row, []).append(figure)
        shown = []
        for number, line in enumerate(self.lines, 1):
            if not line.strip():
                continue
            marks = "; ".join(f".{f.column} = {f.cell.raw}" for f in by_line.get(number, []))
            shown.append(f"{letter}{number} {line.strip()}" + (f" {{{marks}}}" if marks else ""))
        return "\n".join(shown)


AnySource = Source | TextSource

# "Revenue      431.0   412.6": columns made with spaces, as in text copied from a report.
_COLUMNS = re.compile(r"[^\s|](?:\s{2,}|\t)\s*[$(\d.\u20ac\u00a3-]")
_STATED_UNIT = re.compile(
    r"\bin\s+(?:\w+\s+){0,3}(?:thousands|millions|billions)\b|\$\s?'?000", re.I
)
_UNIT_NOTE = re.compile(rf"{_STATED_UNIT.pattern}|\((?:{'|'.join(SCALES)})\)", re.I)
_LOOK_BACK = 40  # lines above a table to search for "(in millions)"


def read_text(path: Path, name: str | None = None, units: str | None = None) -> TextSource:
    data = path.read_bytes()
    text = decode(data, path)
    if not text.strip():
        raise ValueError(f"{path} is empty")
    memo = read_memo(text)
    lines = tuple(re.split(r"\r\n|\r|\n", text))
    default = SCALES[units] if units else None
    figures: list[Place] = []
    for number in memo.checked:
        if number.value is None:
            continue
        column = 1 + sum(figure.row == number.line for figure in figures[-50:])
        figures.append(_place(number, column, name or path.stem, lines, default))
    return TextSource(
        name or path.stem, str(path), hashlib.sha256(data).hexdigest(), lines, tuple(figures)
    )


def _place(
    number: MemoNumber, column: int, source: str, lines: tuple[str, ...], default: int | None
) -> Place:
    assert number.value is not None
    line = lines[number.line - 1]
    value, unit = number.value, number.unit
    # In prose the words around a figure are its name; `quote` keeps the whole sentence.
    row_name, heading, corner = number.labels or (number.claim, "", "")
    quote, title, unread = number.sentence, corner, ""
    in_columns = not number.labels and _has_columns(line)
    if number.labels:
        quote = " ".join(line.split())
    elif in_columns:
        quote = " ".join(line.split())
        row_name = re.split(r"\s{2,}|\t", line.strip())[0]
        heading, unread = _heading_above(lines, number.line, column)
        if number.text.startswith("(") or number.sign_unclear:
            value = -abs(value)

    if unit.kind is Kind.AMOUNT and unit.scale is None:
        if number.labels or in_columns:
            title, scale = _unit_above(lines, number.line, title)
            if scale:
                unit = Unit(unit.kind, unit.currency, scale, title)
            elif default:
                unit = Unit(
                    unit.kind, unit.currency, default, f"{SCALE_NAMES[default]}, from --units"
                )
        else:  # "$431,000" in a sentence means what it says, unless the sentence adds a unit
            stated = scale_in(number.sentence) if _STATED_UNIT.search(number.sentence) else None
            unit = Unit(unit.kind, unit.currency, stated or 1)
    return Place(
        source,
        number.line,
        column,
        row_name,
        number.heading,
        heading,
        number.line,
        Cell(number.text, value, number.decimals, unit.kind, unit.currency, unit.scale),
        unit,
        title,
        quote,
        number.direction,
        prose=not number.labels and not in_columns,
        unread=unread,
    )


@lru_cache(maxsize=256)
def _has_columns(line: str) -> bool:
    """Kept, because every figure of a line asks this about the whole line."""
    return _COLUMNS.search(line) is not None


_PERIOD = re.compile(
    r"(?:(?:Q[1-4]|H[12]|[1-4]Q|[A-Z][a-z]{2,8}\.?(?:\s\d{1,2},?)?)\s)?(?:19|20)\d\d\b|\bFY\s?\d\d\b"
)
_FIGURE = re.compile(
    r"(?:\s{2,}|\t|\s(?=\$))\(?[$\u20ac\u00a3]?\s?\(?-?\d[\d,.]*%?\)?|\s{2,}[-\u2013\u2014](?=\s|$)"
)


def _heading_above(lines: tuple[str, ...], line: int, column: int) -> tuple[str, str]:
    """The heading of a column made with spaces, or why there is none.

    The nearest line above with periods must have one for each figure of this line.
    """
    figures = _FIGURE.findall(lines[line - 1])
    filled = [index for index, figure in enumerate(figures) if re.search(r"\d", figure)]
    if len(figures) < 2:
        return "", ""
    for text in reversed(lines[max(0, line - 1 - _LOOK_BACK) : line - 1]):
        periods = _PERIOD.findall(text)
        if len(periods) > 1 and not _FIGURE.search(_PERIOD.sub("", text)):
            if len(periods) == len(figures) and column <= len(filled):
                return " ".join(periods[filled[column - 1]].split()), ""
            break
    return "", "the columns of this text table have no headings that code can match"


def _unit_above(lines: tuple[str, ...], line: int, title: str) -> tuple[str, int | None]:
    """The nearest "(in millions)" above a table line, and the words around it."""
    for text in reversed(lines[max(0, line - 1 - _LOOK_BACK) : line - 1]):
        if _STATED_UNIT.search(text) and (scale := scale_in(text)):
            words = " ".join(text.replace("|", " ").split())
            return (f"{title} {words}".strip() if title not in words else words), scale
    return title, None


# --- several sources ----------------------------------------------------------

_ADDRESS = re.compile(r"([A-Z])([0-9]{1,6})\.([0-9]{1,4})")
ADDRESS = re.compile(r"[A-Z][0-9]+\.[0-9]+")  # anywhere in a calculation
_LINE = re.compile(r"([A-Z])([0-9]{1,6})")


@dataclass(frozen=True)
class SourceFile:
    """A file to read, as the user gave it."""

    path: Path
    name: str | None = None
    sheet: str | None = None  # only this sheet of a workbook


@dataclass(frozen=True)
class Library:
    sources: tuple[AnySource, ...]
    # Units that no source states, by `Place.unit_key`. Every use of one is reported.
    assumed: Mapping[str, int] = field(default_factory=dict)
    notices: tuple[str, ...] = ()  # what was left out
    files: tuple[SourceFile, ...] = ()  # to read the same sources again

    def __post_init__(self) -> None:
        names = [source.name for source in self.sources]
        if twice := sorted({name for name in names if names.count(name) > 1}):
            raise ValueError(f"two sources are called {twice[0]}: give each its own NAME=FILE")
        if len(names) > MAX_SOURCES:
            raise ValueError(
                f"{len(names)} tables and texts given, the most is {MAX_SOURCES}: for a workbook, "
                "name the sheets you need as FILE.xlsx#SHEET"
            )

    def find(self, address: str) -> Place | None:
        """The figure at an address, or None if there is no figure there."""
        match = _ADDRESS.fullmatch(address.strip())
        source = self._source(match[1]) if match else None
        place = source.at(int(match[2]), int(match[3])) if match and source else None
        return self._with_unit(place) if place else None

    def has_source(self, address: str) -> bool:
        return re.match(r"[A-Z][0-9]", address) is not None and self._source(address[0]) is not None

    def row_of(self, address: str) -> tuple[AnySource, int] | None:
        """The source and the row or line that "B12.1" or "B12" points to."""
        match = _ADDRESS.fullmatch(address.strip()) or _LINE.fullmatch(address.strip())
        source = self._source(match[1]) if match else None
        return (source, int(match[2])) if match and source else None

    def _source(self, letter: str) -> AnySource | None:
        index = ord(letter) - ord("A")
        return self.sources[index] if index < len(self.sources) else None

    def places(self) -> Iterator[Place]:
        yield from self._places

    @cached_property
    def _places(self) -> tuple[Place, ...]:
        """Kept, because every number in the memo is compared with every figure."""
        return tuple(self._with_unit(p) for source in self.sources for p in source.places())

    @cached_property
    def by_source(self) -> dict[str, tuple[Place, ...]]:
        found: dict[str, list[Place]] = {}
        for place in self._places:
            found.setdefault(place.source, []).append(place)
        return {name: tuple(places) for name, places in found.items()}

    def _with_unit(self, place: Place) -> Place:
        scale = self.assumed.get(place.unit_key)
        if scale is None or place.unit.scale is not None:
            return place
        return replace(
            place, unit=replace(place.unit, scale=scale, text=f"{SCALE_NAMES[scale]}, assumed")
        )

    def render(self) -> str:
        parts = []
        for index, source in enumerate(self.sources):
            letter = chr(ord("A") + index)
            kind = "text" if isinstance(source, TextSource) else "table"
            parts.append(
                f"=== Source {letter}: {source.name} ({kind}) ===\n{source.render(letter)}"
            )
        return "\n\n".join(parts)


def parse_spec(spec: str) -> SourceFile:
    """Split "name=file.xlsx#sheet" into its parts."""
    # "a=b.csv" can itself be a file; an existing file wins.
    if Path(spec).exists():
        return SourceFile(Path(spec))
    name, equals, file = spec.partition("=")
    if not equals:
        name, file = "", spec
    elif not name.strip():
        raise ValueError(f"{spec}: the name before = is empty")
    path, mark, sheet = file.rpartition("#")
    if mark and not Path(file).exists() and Path(path).suffix.lower() in EXCEL_TYPES:
        return SourceFile(Path(path), name.strip() or None, sheet)
    return SourceFile(Path(file), name.strip() or None)


def _load(
    file: SourceFile, name: str, units: str | None
) -> tuple[Sequence[AnySource], tuple[str, ...]]:
    """The tables or the text of a file, and the sheets that were not read."""
    path = file.path
    kind = path.suffix.lower()
    if kind in EXCEL_TYPES:
        return read_sheets(path, name, file.sheet, units)
    if kind in TABLE_TYPES:
        return [read_source(path, name, units)], ()
    if kind in TEXT_TYPES:
        return [read_text(path, name, units)], ()
    accepted = ", ".join((*TABLE_TYPES, *TEXT_TYPES))
    raise ValueError(f"{path}: a source must be one of {accepted}")


def sources_from(specs: Sequence[str], units: str | None = None) -> Library:
    """Read files given as "file.csv", "name=file.csv" or "file.xlsx#sheet"."""
    return read_sources([parse_spec(spec) for spec in specs], units)


def read_sources(files: Iterable[SourceFile], units: str | None = None) -> Library:
    """Read files with the names the user gave, if any.

    The same file given twice without a name is read once.
    """
    seen = set()
    wanted = []
    for file in files:
        key = (file.path.resolve(), file.sheet)
        if file.name is None:
            if key in seen:
                continue
            seen.add(key)
        wanted.append(file)
    sources: list[AnySource] = []
    notices = []
    for file, name in zip(wanted, names_of(wanted), strict=True):
        found, hidden = _load(file, name, units)
        sources += found
        if hidden:
            notices.append(f"{file.path.name}: hidden sheets were not read: {', '.join(hidden)}")
    texts = [source for source in sources if isinstance(source, TextSource)]
    return Library(
        tuple(
            source if isinstance(source, TextSource) else _with_stated_unit(source, texts)
            for source in sources
        ),
        notices=tuple(notices),
        files=tuple(wanted),
    )


def _with_stated_unit(table: Source, texts: Sequence[TextSource]) -> Source:
    """Take a table's unit from a page of text, if the page names the table next to its unit.

    A unit somewhere on the page is not enough: it may belong to another table.
    """
    if table.stated_scale or table.default_scale:
        return table
    names = [plain(Path(table.path).name)]
    if len(plain(table.title).split()) > 1:
        names.append(plain(table.title))
    found: dict[int, str] = {}
    for text in texts:
        for index, line in enumerate(text.lines):
            if not any(name in plain(line) for name in names):
                continue
            for near in text.lines[index : index + 2]:
                if _UNIT_NOTE.search(near) and (scale := scale_in(near)):
                    found.setdefault(scale, f"stated in {text.name} line {index + 1}")
                    break
    if len(found) != 1:
        return table
    ((scale, where),) = found.items()
    return replace(table, default_scale=scale, default_from=where)


def names_of(files: Sequence[SourceFile]) -> list[str]:
    """A different name for every file: its stem, or as much more of its path as it takes.

    "2014.csv" next to "2014.txt" is a table and the text around it, not a mistake. Only two
    equal names that the user typed are one, and `Library` refuses those.
    """
    names = [file.name or file.path.stem for file in files]
    longest = max((len(file.path.resolve().parts) for file in files), default=0)
    for parts in range(1, longest + 1):
        repeated = {name for name in names if names.count(name) > 1}
        for index, file in enumerate(files):
            if file.name is None and names[index] in repeated:
                names[index] = "/".join(file.path.resolve().parts[-parts:])
    return names


_QUOTE_REACH = 10  # lines above and below an address that its quote may cover


def quote_in(quote: str, source: AnySource, line: int) -> bool:
    """Whether a quote is really in a text source, around the line it is given for.

    Spacing, Markdown and dash styles do not count.
    """
    if not isinstance(source, TextSource):
        return False
    wanted = plain(quote)
    near = source.lines[max(0, line - 1 - _QUOTE_REACH) : line + _QUOTE_REACH]
    return bool(wanted) and wanted in plain("\n".join(near))


def holds_figure(quote: str, figure: str) -> bool:
    """Whether a quote contains a figure as a whole: "18%" does not contain "8%"."""
    return re.search(rf"(?<![\d.,]){re.escape(plain(figure))}(?![.,]?\d)", plain(quote)) is not None


_PLAIN = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"}
    | {"\u2212": "-", "*": "", "`": "", "|": " "}
)


def plain(text: str) -> str:
    return " ".join(text.translate(_PLAIN).split()).lower()
