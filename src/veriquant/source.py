"""Read the user's source tables.

FinQA's own cell reader (`dsl.parse_cell`) stays as it is, because the published results
depend on it. This one reads what people export from spreadsheets: brackets for negative
numbers, any currency, footnote marks. A cell it cannot read has no value, never a guess.
"""

import csv
import hashlib
import io
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Any, TypeVar

from veriquant.excel import Block, Line, Workbook, read_workbook
from veriquant.units import (
    CURRENCY,
    PERCENT_KINDS,
    SCALE_NAMES,
    SCALES,
    TIME_KINDS,
    TIME_WORD,
    Kind,
    Unit,
    currency_code,
    currency_in,
    is_rate,
    kind_in,
    scale_in,
    time_kind,
)

T = TypeVar("T")

# --- cells --------------------------------------------------------------------

NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+"
_MINUS = str.maketrans({"\u2212": "-", "\u2013": "-", "\u2014": "-", "\u00a0": " ", "\u202f": " "})
_CELL = re.compile(
    rf"(?P<sign>[-+])?\s*(?P<money1>{CURRENCY})?\s*(?P<open>\()?\s*(?P<money2>{CURRENCY})?\s*"
    rf"(?P<sign2>[-+])?\s*(?P<number>{NUMBER})\s*(?P<unit>%|x\b|bps\b|k\b|mn?\b|mm\b|bn?\b"
    rf"|thousand\b|million\b|billion\b)?\s*(?P<close>\))?\s*(?P<percent>%)?\s*"
    rf"(?P<money3>{CURRENCY})?\s*(?P<time>\b{TIME_WORD}\b)?\s*(?P<rest>.*)",
    re.I | re.S,
)
_NOTES = re.compile(
    r"(?:\s*(?:\*+|[\u2020\u2021\u00a7#]+|[\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+"
    r"|\[[0-9a-z]{1,3}\]|\((?:[0-9]{1,2}|[a-z]|[ivx]{1,4})\)))+",
    re.I,
)
_EMPTY = re.compile(
    rf"(?:{CURRENCY})?\s*(?:-+|\.{{2,3}}|\u2026|n/?\.?a\.?|n\.?m\.?|nil)?\s*%?", re.I
)
_CELL_SCALES = {
    "k": 10**3,
    "thousand": 10**3,
    "m": 10**6,
    "mn": 10**6,
    "mm": 10**6,
    "million": 10**6,
    "b": 10**9,
    "bn": 10**9,
    "billion": 10**9,
}


@dataclass(frozen=True)
class Cell:
    """One table cell. `value` is None for a blank, a dash, n/a and anything unreadable."""

    raw: str
    value: Decimal | None = None
    decimals: int = 0
    kind: Kind | None = None  # only what the cell itself says, e.g. a % sign
    currency: str | None = None
    scale: int | None = None
    empty: bool = False  # says there is no figure, as opposed to words

    @property
    def digits(self) -> str:
        """The number as printed, without currency, brackets or unit: "-258.6"."""
        return "" if self.value is None else f"{self.value:,.{self.decimals}f}"


def read_cell(raw: str) -> Cell:
    text = raw.translate(_MINUS).strip()
    if _EMPTY.fullmatch(text):
        return Cell(raw, empty=True)
    match = _CELL.fullmatch(text)
    if match is None or len(match["number"]) > 30:
        return Cell(raw)
    # Half a pair of brackets, or a minus inside or outside them, could mean anything.
    if bool(match["open"]) != bool(match["close"]):
        return Cell(raw)
    signs = [sign for sign in (match["sign"], match["sign2"]) if sign]
    if len(signs) + bool(match["open"]) > 1:
        return Cell(raw)
    currencies = {match[name] for name in ("money1", "money2", "money3") if match[name]}
    if len(currencies) > 1 or (match["unit"] and match["percent"]):
        return Cell(raw)
    if not _is_note(match["rest"], match["number"]):
        return Cell(raw)
    if match["time"] and (
        currencies or signs or match["unit"] or match["percent"] or match["open"]
    ):
        return Cell(raw)

    value = Decimal(match["number"].replace(",", ""))
    if match["time"]:
        decimals = len(match["number"].partition(".")[2])
        return Cell(raw, value, decimals, time_kind(match["time"]))
    unit = (match["unit"] or match["percent"] or "").lower()
    kinds = {"%": Kind.PERCENT, "x": Kind.RATIO, "bps": Kind.POINTS}
    decimals = len(match["number"].partition(".")[2])
    if unit == "bps":
        value, decimals = value / 100, decimals + 2
    return Cell(
        raw,
        -value if match["open"] or "-" in signs else value,
        decimals,
        kinds.get(unit),
        currency_code(currencies.pop().upper()) if currencies else None,
        _CELL_SCALES.get(unit),
    )


def _is_note(rest: str, number: str) -> bool:
    """Whether the end of a cell is a footnote mark, or the same number in brackets again."""
    if not rest or _NOTES.fullmatch(rest):
        return True
    again = re.sub(r"[\s$%]", "", rest)
    return again == f"({number})"


# --- tables -------------------------------------------------------------------


_NUMBER_OF = re.compile(r"\bnumber of (?:\w+ )?(?:shares|securities|options|units|awards)\b", re.I)


def _names_shares(name: str, section: str, title: str, heading: str) -> bool:
    """Whether a row counts shares, also as "Average shares outstanding > Diluted"."""
    if _NUMBER_OF.search(heading) or re.fullmatch(r"\W*shares\W*", heading, re.I):
        return True
    if re.search(r"\bshares\b", name, re.I):
        return True
    if not section and re.match(r"\s*(?:basic|diluted)\b", name, re.I):
        section = title  # a table of nothing else
    if not re.search(r"\bshares\b", section, re.I):
        return False
    money = (
        r"\b(?:amounts?|values?|costs?|prices?|paid|proceeds|dollars?|income|earnings|loss)\b|[$%]"
    )
    return not re.search(money, f"{section} {name}", re.I)


@dataclass(frozen=True)
class Row:
    name: str
    section: str
    line: int  # in the file, counted from 1
    cells: tuple[Cell, ...]
    account: str = ""  # its name, if the first column holds only a code such as 4000
    note: str = ""  # its footnote, if the table has one for it


@dataclass(frozen=True)
class Place:
    """One figure in a source, with everything the source says about it.

    In a text file, `row` is the line and `column` counts the figures on that line.
    """

    source: str
    row: int
    column: int
    name: str
    section: str
    heading: str
    line: int
    cell: Cell
    unit: Unit
    title: str = ""  # what stands above the table
    quote: str = ""  # in a text file: the sentence or table line
    direction: str | None = None  # in a text file: "up" for the 5% in "rose 5%"
    prose: bool = False  # in a sentence, so `name` is only the words around the figure
    above: str = ""  # the row above: "Total" says little without it
    rows: tuple[str, ...] = ()  # the names of all rows of the table
    headings: tuple[str, ...] = ()
    note: str = ""  # the footnote its label refers to
    unread: str = ""  # why code cannot tell which row or column this is
    cell_name: str = ""  # in a workbook: "Income!C5"
    table: "Source | None" = field(default=None, repr=False, compare=False)

    @property
    def description(self) -> str:
        """All the words the source uses for this figure."""
        parts = (self.title, self.section, self.name, self.heading, self.quote, self.note)
        return " | ".join(part for part in parts if part)

    @property
    def unit_key(self) -> str:
        """Which figures share a unit. Shares may be counted in another one than the money."""
        return f"{self.source} {'count' if self.counts_shares else self.unit.kind}"

    @property
    def counts_shares(self) -> bool:
        money = self.unit.kind is not Kind.AMOUNT or self.unit.currency
        return not money and _names_shares(self.name, self.section, self.title, self.heading)

    @property
    def full_name(self) -> str:
        name = self.name or f"row {self.row}"
        return f"{self.section} > {name}" if self.section else name

    @property
    def full_heading(self) -> str:
        return self.heading or f"column {self.column}"


@dataclass(frozen=True)
class Source:
    """A table. Rows and columns are numbered from 1; the row names are not a column."""

    name: str
    path: str
    sha256: str
    title: str  # everything above the table and in its top-left cell
    headings: tuple[str, ...]
    rows: tuple[Row, ...]
    default_scale: int | None = None  # used only where the table says nothing
    default_from: str = "from --units"
    sheet: str = ""
    letters: tuple[str, ...] = ()  # in a workbook: the letter of each column
    below: tuple[str, ...] = ()  # lines of text under the last figures

    @property
    def stated_scale(self) -> int | None:
        return scale_in(self.title)

    @property
    def scale_name(self) -> str | None:
        """The unit of the table as a whole, for the JSON output."""
        scale = self.stated_scale or self.default_scale
        return SCALE_NAMES[scale] if scale else None

    def at(self, row: int, column: int) -> Place | None:
        """The cell at a row and column number, or None if there is no such cell."""
        if not 1 <= row <= len(self.rows) or column < 1:
            return None
        found = self.rows[row - 1]
        if column > len(found.cells):
            return None
        cell = found.cells[column - 1]
        heading = self.headings[column - 1] if column <= len(self.headings) else ""
        return Place(
            self.name,
            row,
            column,
            found.account or found.name,
            found.section,
            heading,
            found.line,
            cell,
            self._unit(cell, found, heading),
            self.title,
            above=self.rows[row - 2].name if row > 1 else "",
            rows=self._row_names,
            headings=self.headings,
            note=found.note,
            unread=self._unread(found, column, heading),
            cell_name=self._cell_name(found.line, column),
            table=self,
        )

    def _cell_name(self, line: int, column: int) -> str:
        if not self.sheet:
            return ""
        plain_name = re.fullmatch(r"[^\W\d]\w*", self.sheet)
        sheet = self.sheet if plain_name else "'" + self.sheet.replace("'", "''") + "'"
        return f"{sheet}!{self.letters[column - 1]}{line}"

    def _unread(self, row: Row, column: int, heading: str) -> str:
        if not re.search(r"[^\W\d_]", f"{row.name}{row.account}{row.section}") and not years_in(
            row.name
        ):
            return "its row has no name"
        return "its column has no heading" if not heading and self._has_columns else ""

    @cached_property
    def _has_columns(self) -> bool:
        """Whether more than one column holds numbers, so that a heading is needed."""
        filled = {
            c for r in self.rows for c, cell in enumerate(r.cells, 1) if cell.value is not None
        }
        return len(filled) > 1

    @cached_property
    def _row_names(self) -> tuple[str, ...]:
        return tuple(row.account or row.name for row in self.rows)

    @cached_property
    def _is_index(self) -> bool:
        """Whether the table follows what 100 became, as stock performance tables do."""
        words = " ".join((self.title, *self.headings, *self._row_names))
        column = [row.cells[0].value for row in self.rows if row.cells]
        row = [cell.value for cell in self.rows[0].cells if not cell.empty]
        named = _INDEX.search(words) is not None
        return any(
            all(value == 100 for value in start) and (named or len(start) > 1)
            for start in (column, row)
            if start
        )

    def places(self) -> Iterator[Place]:
        """Every cell that holds a number."""
        for r, row in enumerate(self.rows, 1):
            for c, cell in enumerate(row.cells, 1):
                if cell.value is not None and (place := self.at(r, c)):
                    yield place

    def render(self, letter: str) -> str:
        """The table with an address for every cell: ".2" in row "A5" is cell "A5.2"."""
        rows = []
        if self.title:
            rows.append(f"Title: {_one_line(self.title)}")
        width = max(len(row.cells) for row in self.rows)
        headings = [_one_line(heading) for heading in self.headings] + [""] * width
        columns = " | ".join(
            f".{c} = {headings[c - 1] or 'no heading'}" for c in range(1, width + 1)
        )
        rows.append(f"Columns: {columns}")
        for number, row in enumerate(self.rows, 1):
            name = " > ".join(part for part in (row.section, row.name or "no name") if part)
            cells = [
                f".{c} {_one_line(cell.raw)}"
                for c, cell in enumerate(row.cells, 1)
                if not cell.empty
            ]
            rows.append(" | ".join([f"{letter}{number} {_one_line(name)}", *cells]))
        rows += [f"Below the table: {_one_line(line)}" for line in self.below]
        return "\n".join(rows)

    def _unit(self, cell: Cell, row: Row, heading: str) -> Unit:
        labels = (row.name, row.section, heading)
        kinds = [kind for label in (heading, row.name, row.section) if (kind := kind_in(label))]
        if cell.currency:  # it is money, whatever the row is called
            kinds = [kind for kind in kinds if kind is Kind.PER_SHARE]
        # The heading comes first: a "% change" column holds percentages in every row.
        kind = cell.kind or (kinds[0] if kinds else Kind.AMOUNT)
        if not (kinds or cell.currency or currency_in(self.title) or self.stated_scale):
            kinds = [k for k in (kind_in(self.title),) if k in TIME_KINDS]
        stated = (
            cell.scale or _first(scale_in, labels) or (1 if any(map(is_rate, labels)) else None)
        )
        currency = cell.currency or _first(currency_in, (*labels, self.title))

        if kind in PERCENT_KINDS | TIME_KINDS or kind in (Kind.RATIO, Kind.POINTS):
            return Unit(kind, None, 1)
        if kind is Kind.PER_SHARE:
            return Unit(kind, currency, 1)
        if kind is Kind.COUNT:
            # "USD in millions" cannot be about people. "In thousands" could be.
            table = None if currency_in(self.title) else self.stated_scale or self.default_scale
            return Unit(kind, None, stated or (1 if table in (None, 1) else None))
        # Shares are often counted in another unit than the money around them.
        shares = _names_shares(row.name, row.section, self.title, heading) and not cell.currency
        if shares and not stated and self.stated_scale and currency_in(self.title):
            return Unit(kind, None, None)
        if stated:
            return Unit(kind, currency, stated)
        if self.stated_scale:
            return Unit(kind, currency, self.stated_scale, self.title)
        if not self.default_scale and (self._is_index or _INDEX_ROW.search(row.name)):
            return Unit(kind, currency, 1, "index")
        text = f"{self.scale_name}, {self.default_from}" if self.default_scale else ""
        return Unit(kind, currency, self.default_scale, text)


_INDEX = re.compile(
    r"\bindex(?:ed)?\b|\$\s?100\b|\b(?:share|stock)holder returns?\b|\bcumulative\b", re.I
)
_INDEX_ROW = re.compile(r"\bindex(?:\s*\([^)]*\))?\s*$", re.I)


def years_in(text: str) -> set[int]:
    months = re.findall(
        r"\b(?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sept?|Oct|Nov|Dec)(?:-| ?')(\d\d)\b", text, re.I
    )
    full = {int(year) for year in re.findall(r"(?<![\d.,$])((?:19|20)\d\d)(?!\d|[.,]\d)", text)}
    short = re.findall(
        r"(?:\bFY ?'?|'|\b[1-4]Q ?'?|\bQ[1-4] ?'|\bH[12] ?'|\b[12]H ?'?)(\d\d)\b", text
    )
    return full | {2000 + int(year) for year in (*short, *months)}


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _first(find: Callable[[str], T | None], labels: Sequence[str]) -> T | None:
    return next((found for label in labels if (found := find(label)) is not None), None)


def read_source(path: Path, name: str | None = None, units: str | None = None) -> Source:
    """Read a CSV table. `units` is used only where the table states no unit."""
    data = path.read_bytes()
    lines = _lines(decode(data, path), path)
    return _table(lines, path, hashlib.sha256(data).hexdigest(), name or path.stem, units)


def read_sheets(
    path: Path, name: str, sheet: str | None = None, units: str | None = None
) -> tuple[list[Source], tuple[str, ...]]:
    """The tables of an Excel workbook, and the hidden sheets that were not read."""
    data = path.read_bytes()
    book: Workbook = read_workbook(data, path, sheet)
    digest = hashlib.sha256(data).hexdigest()
    several = {block.sheet for block in book.blocks if block.number > 1}
    tables = []
    for block in book.blocks:
        full = name if len(book.blocks) == 1 else f"{name}/{block.sheet}"
        if block.sheet in several:
            full += f" table {block.number}"
        table = _table(block.lines, path, digest, full, units)
        tables.append(replace(table, **_from_sheet(table, block)))
    return tables, book.hidden


def _from_sheet(table: Source, block: Block) -> dict[str, Any]:
    """What a sheet adds. Its name often says the segment or the period, as a title does."""
    says = "" if re.fullmatch(r"(?:sheet|table)\s*\d*", block.sheet, re.I) else block.sheet
    title = ": ".join(part for part in (says, table.title) if part)
    return {"title": title, "sheet": block.sheet, "letters": block.columns[1:]}


def _table(lines: list[Line], path: Path, digest: str, name: str, units: str | None) -> Source:
    title, headings, body = _split(lines, path)
    rows = []
    notes: dict[str, str] = {}
    below: list[str] = []
    section = ""
    last = max((line for line, cells in body if any(c.strip() for c in cells[1:])), default=0)
    for line, cells in body:
        name_cell, values = cells[0].strip(), cells[1:]
        if not any(cell.strip() for cell in cells):
            section = ""  # a blank line ends a section
        elif not any(cell.strip() for cell in values):
            if line > last:
                below.append(name_cell)
            if line > last and (note := _FOOTNOTE.match(name_cell)):
                notes.setdefault(note[1].lower(), " ".join(name_cell.split()))
            else:
                section = name_cell.rstrip(" :")
        else:
            found = tuple(read_cell(cell) for cell in values)
            rows.append(Row(name_cell, section, line, found, _account(name_cell, found)))
    if not rows:
        raise ValueError(f"{path}: found no rows with figures")
    return Source(
        name,
        str(path),
        digest,
        title,
        headings,
        tuple(replace(row, note=footnote_of(row.name, notes)) for row in rows),
        SCALES[units] if units else None,
        below=tuple(below),
    )


def _account(name: str, cells: tuple[Cell, ...]) -> str:
    """ "Revenue" for "4000 | Revenue | 431.0"."""
    if not re.fullmatch(r"[\d.\s-]*", name) or years_in(name) or not cells:
        return ""
    first = cells[0]
    return "" if first.empty or first.value is not None else " ".join(first.raw.split())


# "(1) Includes two smaller sites", below the last figures. Above them it would be a section.
_FOOTNOTE = re.compile(r"\s*\(?([0-9]{1,2}|[a-z]|\*{1,3})\)?\.?\s+(?=(?:\S+\s+){3})", re.I)
_MARK = re.compile(r"\(([0-9]{1,2}|[a-z])\)\s*$|(\*{1,3})\s*$|\[([0-9]{1,2}|[a-z])\]\s*$", re.I)


def footnote_of(label: str, notes: Mapping[str, str]) -> str:
    """The footnote that a label such as "Leases (1)" refers to."""
    mark = _MARK.search(label)
    return notes.get((mark[1] or mark[2] or mark[3]).lower(), "") if mark else ""


def decode(data: bytes, path: Path) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\0" in data:
        raise ValueError(f"{path} is not a plain text file: save it as UTF-8")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")  # what Excel on Windows writes
    except UnicodeDecodeError as error:
        raise ValueError(f"{path}: cannot read the text, save it as UTF-8") from error


def _lines(text: str, path: Path) -> list[tuple[int, list[str]]]:
    """The records with the line each starts on. A quoted cell may span several lines."""
    # strict: an unclosed quote would otherwise swallow the rest of the file into one cell.
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    lines = []
    start = 1
    try:
        for cells in reader:
            lines.append((start, cells or [""]))
            start = reader.line_num + 1
    except csv.Error as error:
        raise ValueError(f"{path} line {start}: {error}") from error
    if not any(cell.strip() for _, cells in lines for cell in cells):
        raise ValueError(f"{path} is empty")
    if max(sum(bool(cell.strip()) for cell in cells) for _, cells in lines) < 2:
        raise ValueError(f"{path} has only one column: save it as comma-separated")
    return lines


def _split(
    lines: list[tuple[int, list[str]]], path: Path
) -> tuple[str, tuple[str, ...], list[tuple[int, list[str]]]]:
    """Separate the title rows, the column headings and the rows below them."""

    def filled(cells: list[str]) -> list[int]:
        return [index for index, cell in enumerate(cells) if cell.strip()]

    head = next(i for i, (_, cells) in enumerate(lines) if len(filled(cells)) >= 2)
    if any(";" in cell or "\t" in cell for cell in lines[head][1]):
        raise ValueError(f"{path} is not separated by commas: save it as comma-separated")
    # ",2024" above "Revenue,431.0" is a heading row too, although only one cell is filled.
    if head and len(filled(lines[head][1])) == 2 and filled(lines[head - 1][1]) == [1]:
        head -= 1

    headings = [" ".join(cell.split()) for cell in lines[head][1]]
    first = head + 1
    if _are_figures(headings[1:]):  # no headings at all: do not lose the first row
        headings, first = [], head
    while headings and first < len(lines) and _is_second_heading(lines[first][1]):
        # "Three months ended,,Year ended," above "2024,2023,2024,2023"
        headings = _join_headings(headings, lines[first][1])
        first += 1

    above = [cell.strip() for _, cells in lines[:head] for cell in cells if cell.strip()]
    title = " ".join([*above, *(name for name in headings[:1] if name)])
    return title, tuple(headings[1:]), lines[first:]


def _are_figures(cells: list[str]) -> bool:
    """Whether a row that should hold headings holds figures. Years are headings."""
    values = [read_cell(cell) for cell in cells if cell.strip()]
    return all(value.value is not None and not _is_year(value.raw) for value in values)


def _is_year(text: str) -> bool:
    return re.fullmatch(r"\s*(?:19|20)[0-9]{2}\s*", text) is not None


def _is_second_heading(cells: list[str]) -> bool:
    values = [cell for cell in cells[1:] if cell.strip()]
    if len(values) < 2 or (cells[0].strip() and not scale_in(cells[0])):
        return False
    return all(_is_year(cell) or _is_words(cell) for cell in values)


def _is_words(text: str) -> bool:
    cell = read_cell(text)
    return cell.value is None and not cell.empty


def _join_headings(upper: list[str], lower: list[str]) -> list[str]:
    joined = [" ".join(part for part in (upper[0], lower[0].strip()) if part)]
    above = ""
    for column in range(1, max(len(upper), len(lower))):
        # A merged cell is exported once, above the first of its columns.
        above = (upper[column] if column < len(upper) else "") or above
        below = lower[column].strip() if column < len(lower) else ""
        joined.append(f"{above} {below}".strip())
    return joined
