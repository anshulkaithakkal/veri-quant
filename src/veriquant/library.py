"""All the sources of one check, and a short address for every figure in them.

A table cell is "A5.2": source A, row 5, column 2. A figure in a text file is "B12.1": source
B, line 12, first figure. The model points at addresses and never copies a value, so a
figure it relies on is always one that code read from the file.
"""

import hashlib
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from veriquant.memo import MemoNumber, read_memo
from veriquant.source import SCALES, Cell, Place, Source, decode, read_source
from veriquant.units import SCALE_NAMES, Kind, Unit, scale_in

TEXT_TYPES = (".txt", ".md")
TABLE_TYPES = (".csv",)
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
        place = _place(number, column, name or path.stem, lines, default)
        if re.search(r"\bto\s+(?:\w+\s+)?$", memo.text[max(0, number.start - 30) : number.start]):
            place = replace(place, direction=None)  # 40% in "fell to 40%" is a level
        figures.append(place)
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
    quote, title = number.sentence, corner
    in_columns = not number.labels and _COLUMNS.search(line) is not None
    if number.labels:
        quote = " ".join(line.split())
    elif in_columns:
        quote = " ".join(line.split())
        row_name = re.split(r"\s{2,}|\t", line.strip())[0]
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
    )


def _unit_above(lines: tuple[str, ...], line: int, title: str) -> tuple[str, int | None]:
    """The nearest "(in millions)" above a table line, and the words around it."""
    for text in reversed(lines[max(0, line - 1 - _LOOK_BACK) : line - 1]):
        if _STATED_UNIT.search(text) and (scale := scale_in(text)):
            words = " ".join(text.replace("|", " ").split())
            return (f"{title} {words}".strip() if title not in words else words), scale
    return title, None


# --- several sources ----------------------------------------------------------

_ADDRESS = re.compile(r"([A-Z])([0-9]{1,6})\.([0-9]{1,4})")
_LINE = re.compile(r"([A-Z])([0-9]{1,6})")


@dataclass(frozen=True)
class Library:
    sources: tuple[AnySource, ...]

    def __post_init__(self) -> None:
        names = [source.name for source in self.sources]
        if twice := sorted({name for name in names if names.count(name) > 1}):
            raise ValueError(f"two sources are called {twice[0]}: give each its own NAME=FILE")
        if len(names) > MAX_SOURCES:
            raise ValueError(f"{len(names)} sources given, the most is {MAX_SOURCES}")

    def find(self, address: str) -> Place | None:
        """The figure at an address, or None if there is no figure there."""
        match = _ADDRESS.fullmatch(address.strip())
        source = self._source(match[1]) if match else None
        return source.at(int(match[2]), int(match[3])) if match and source else None

    def row_of(self, address: str) -> tuple[AnySource, int] | None:
        """The source and the row or line that "B12.1" or "B12" points to."""
        match = _ADDRESS.fullmatch(address.strip()) or _LINE.fullmatch(address.strip())
        source = self._source(match[1]) if match else None
        return (source, int(match[2])) if match and source else None

    def _source(self, letter: str) -> AnySource | None:
        index = ord(letter) - ord("A")
        return self.sources[index] if index < len(self.sources) else None

    def places(self) -> Iterator[Place]:
        for source in self.sources:
            yield from source.places()

    def render(self) -> str:
        parts = []
        for index, source in enumerate(self.sources):
            letter = chr(ord("A") + index)
            kind = "text" if isinstance(source, TextSource) else "table"
            parts.append(
                f"=== Source {letter}: {source.name} ({kind}) ===\n{source.render(letter)}"
            )
        return "\n\n".join(parts)


def _parse(spec: str) -> tuple[Path, str | None]:
    """Split "name=file.csv" into the file and the name, if the user gave one."""
    name, equals, file = spec.partition("=")
    # "a=b.csv" can itself be a file; an existing file wins.
    if not equals or Path(spec).exists():
        return Path(spec), None
    if not name.strip():
        raise ValueError(f"{spec}: the name before = is empty")
    return Path(file), name.strip()


def _load(path: Path, name: str, units: str | None) -> AnySource:
    kind = path.suffix.lower()
    if kind in TABLE_TYPES:
        return read_source(path, name, units)
    if kind in TEXT_TYPES:
        return read_text(path, name, units)
    accepted = ", ".join((*TABLE_TYPES, *TEXT_TYPES))
    raise ValueError(f"{path}: a source must be one of {accepted}")


def sources_from(specs: Sequence[str], units: str | None = None) -> Library:
    """Read files given as "file.csv" or "name=file.csv"."""
    return read_sources([_parse(spec) for spec in specs], units)


def read_sources(files: Iterable[tuple[Path, str | None]], units: str | None = None) -> Library:
    """Read files with the names the user gave, if any.

    The same file given twice without a name is read once.
    """
    seen: dict[Path, Path] = {}
    parsed = []
    for path, given in files:
        if given is None and seen.setdefault(path.resolve(), path) is not path:
            continue
        parsed.append((path, given))
    names = _names(parsed)
    return Library(
        tuple(_load(path, name, units) for (path, _), name in zip(parsed, names, strict=True))
    )


def _names(files: Sequence[tuple[Path, str | None]]) -> list[str]:
    """A different name for every file: its stem, or as much more of its path as it takes.

    "2014.csv" next to "2014.txt" is a table and the text around it, not a mistake. Only two
    equal names that the user typed are one, and `Library` refuses those.
    """
    names = [given or path.stem for path, given in files]
    longest = max((len(path.resolve().parts) for path, _ in files), default=0)
    for parts in range(1, longest + 1):
        repeated = {name for name in names if names.count(name) > 1}
        for index, (path, given) in enumerate(files):
            if given is None and names[index] in repeated:
                names[index] = "/".join(path.resolve().parts[-parts:])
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
