"""Read the sheets of an Excel workbook as rows of text, for the same table reader as CSV files.

A cell is written the way Excel shows it, with more digits if it has them: "6.29%" for a cell that
shows 6.3%. Only saved results are read. No formula is run, and one without a result is an error,
because a figure that silently goes missing would look like one the source does not have.
"""

import io
import re
import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

EXCEL_TYPES = (".xlsx", ".xlsm")
MAX_UNPACKED = 200_000_000  # bytes; a small file can unpack to gigabytes
MAX_CELLS = 200_000  # for each sheet
_DIGITS = 12  # Excel keeps 15, and the last ones are noise from binary fractions

Line = tuple[int, list[str]]  # the row number in the sheet, and its cells


@dataclass(frozen=True)
class Block:
    """One table of a sheet, with the text above it."""

    sheet: str
    number: int  # 1 for the first table of the sheet
    columns: tuple[str, ...]  # the letter of each column
    lines: list[Line]


@dataclass(frozen=True)
class Workbook:
    blocks: tuple[Block, ...]
    hidden: tuple[str, ...]  # sheets that were not read because they are hidden


def read_workbook(data: bytes, path: Path, sheet: str | None = None) -> Workbook:
    """All visible sheets with figures, or only `sheet`."""
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as packed:
            if sum(item.file_size for item in packed.infolist()) > MAX_UNPACKED:
                raise ValueError(f"{path} is too large: save the sheets you need in a new file")
        shown = load_workbook(io.BytesIO(data), data_only=True)
        written = load_workbook(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, OSError) as error:
        raise ValueError(f"{path} cannot be read as Excel: {error}") from error

    names = [ws.title for ws in shown.worksheets]
    if sheet is not None:
        named = [name for name in names if name.casefold() == sheet.strip().casefold()]
        if not named:
            raise ValueError(f"{path} has no sheet {sheet!r}, only {', '.join(names)}")
        names = named
    blocks, hidden = [], []
    for name in names:
        ws = shown[name]
        if ws.sheet_state != "visible" and sheet is None:
            hidden.append(name)
            continue
        if ws.max_row * ws.max_column > MAX_CELLS:
            raise ValueError(f"{path}: sheet {name!r} is too large, copy the part you need")
        _refuse_missing_results(ws, written[name], path)
        grid = [[_text(cell) for cell in row] for row in ws.iter_rows()]
        found = [part for part in _tables(grid) if _has_figures(part[1])]
        blocks += [
            Block(name, number, letters, lines) for number, (letters, lines) in enumerate(found, 1)
        ]
    if not blocks:
        where = f"sheet {names[0]!r}" if sheet is not None else "its visible sheets"
        raise ValueError(f"{path}: found no table with figures in {where}")
    return Workbook(tuple(blocks), tuple(hidden))


def _refuse_missing_results(shown: Any, written: Any, path: Path) -> None:
    missing = [
        cell.coordinate
        for row in written.iter_rows()
        for cell in row
        if cell.data_type == "f" and shown[cell.coordinate].value is None
    ]
    if missing:
        many = f"{len(missing)} formulas" if len(missing) > 1 else "1 formula"
        raise ValueError(
            f"{path}: sheet {written.title!r} has {many} without a saved result, the first in "
            f"{missing[0]}. Open the file in Excel, save it, and try again"
        )


# --- cells --------------------------------------------------------------------

_LITERAL = re.compile(r'"([^"]*)"|\\(.)')
_SYMBOL = re.compile(r"\[\$([^\]-]*)(?:-[^\]]*)?\]")
_SUFFIX = re.compile(r"\s*(%|x|bps|k|mn?|mm|bn?|thousand|million|billion)\s*", re.I)
_MONEY = re.compile(r"US\$|[$\u20ac\u00a3\u00a5]|\b(?:USD|EUR|GBP|JPY|CHF|CAD|AUD)\b")


def _text(cell: Any) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, int | float):
        return number_text(value, cell.number_format or "General")
    if isinstance(value, datetime | date):
        return _date_text(value, cell.number_format or "")
    if isinstance(value, time):
        return value.isoformat()
    return str(value)


def number_text(value: int | float, number_format: str) -> str:
    """The number as its format shows it, but with two more decimals if it has them."""
    section = number_format.split(";")[0]
    literals = " ".join(a or b for a, b in _LITERAL.findall(section))
    symbol = " ".join(_SYMBOL.findall(section))
    plain = _LITERAL.sub("", _SYMBOL.sub("", section))
    plain = re.sub(r"\[[^\]]*\]|_.|\*.", "", plain)  # colours, spacing and fill
    exact = Decimal(f"{value:.{_DIGITS}g}")

    digits = re.search(r"[#0?][#0?,]*(?:\.([#0?]*))?(,*)", plain)
    if not digits or re.search(r"[eE][+-]|/", plain) or number_format == "General":
        return _plain_number(exact, None, grouped=False)
    percent = "%" in plain
    if percent:
        exact *= 100
    # A comma after the last digit shows thousands, two show millions.
    behind = re.search(r"(,+)(?:\.[#0?]*)?$", digits[0])
    scale = len(digits[2]) or (len(behind[1]) if behind else 0)
    exact = exact / 1000**scale if scale else exact
    text = _plain_number(exact, len(digits[1] or ""), grouped="," in digits[0].rstrip(","))
    money = _MONEY.search(f"{symbol} {literals} {plain}")
    suffix = _SUFFIX.fullmatch(literals.replace(money[0], "") if money else literals)
    if money:
        sign, text = ("-", text[1:]) if text.startswith("-") else ("", text)
        text = f"{sign}{money[0]}{' ' if money[0].isalpha() else ''}{text}"
    if percent:
        return f"{text}%"
    return f"{text}{suffix[1]}" if suffix else text


def _plain_number(value: Decimal, shown: int | None, grouped: bool) -> str:
    """`shown` is the number of decimals the format shows, or None for all there are."""
    if shown is not None:
        value = round(value, shown + 2)
    whole, _, decimals = f"{abs(value):f}".partition(".")
    decimals = decimals.rstrip("0").ljust(shown or 0, "0")
    whole = f"{int(whole):,}" if grouped else whole
    negative = value < 0 and any(digit in "123456789" for digit in whole + decimals)
    return f"{'-' if negative else ''}{whole}{'.' if decimals else ''}{decimals}"


def _date_text(value: date, number_format: str) -> str:
    shown = _LITERAL.sub("", number_format).lower()
    if "d" in shown or ("m" not in shown and "y" not in shown):
        return f"{value:%B} {value.day}, {value.year}"
    return f"{value:%B %Y}" if "m" in shown else str(value.year)


# --- the tables of a sheet ----------------------------------------------------


def _tables(grid: list[list[str]]) -> Iterator[tuple[tuple[str, ...], list[Line]]]:
    """The tables that stand below or beside each other, each with the letters of its columns."""
    from openpyxl.utils import get_column_letter

    rows = [(number, cells) for number, cells in enumerate(grid, 1)]
    for first, last in _side_by_side(grid):
        letters = tuple(get_column_letter(column + 1) for column in range(first, last))
        part = [(number, cells[first:last]) for number, cells in rows]
        for lines in _below_each_other(part):
            # The first column with text holds the row names, also if the table starts in B.
            yield letters, lines


def _side_by_side(grid: list[list[str]]) -> list[tuple[int, int]]:
    """Column ranges. An empty column splits a sheet only if row names follow it."""
    width = max((len(row) for row in grid), default=0)
    used = [any(row[c].strip() for row in grid) for c in range(width)]
    if True not in used:
        return []
    starts = [used.index(True)]
    for column in range(starts[0] + 1, width):
        if used[column] and not used[column - 1]:
            filled = [row[column] for row in grid if row[column].strip()]
            words = sum(_is_words(cell) for cell in filled)
            right = [row[column + 1 :] for row in grid]
            if words * 2 > len(filled) and any(_is_figure(cell) for row in right for cell in row):
                starts.append(column)
    ends = [*starts[1:], width - used[::-1].index(True)]
    return list(zip(starts, ends, strict=True))


def _below_each_other(lines: Sequence[Line]) -> Iterator[list[Line]]:
    """Split at empty rows, where a row of headings follows and there were figures before."""
    groups: list[list[Line]] = [[]]
    for line in lines:
        if any(cell.strip() for cell in line[1]):
            groups[-1].append(line)
        elif groups[-1]:
            groups.append([])
    table: list[Line] = []
    for group in filter(None, groups):
        if _starts_with_headings(group) and _has_figures(table):
            # A line of its own just above the headings is the title of this table.
            title = []
            if len(table) > 1 and _is_title(table[-1], table[-2]):
                title = [table.pop()]
            yield table
            table = title
        if table:
            table.append((table[-1][0] + 1, [""] * len(group[0][1])))  # ends a section
        table += group
    if table:
        yield table


def _starts_with_headings(group: Sequence[Line]) -> bool:
    for _, cells in group:
        values = [cell for cell in cells[1:] if cell.strip()]
        if values:
            headings = all(_is_year(cell) or _is_words(cell) for cell in values)
            return headings and (len(values) > 1 or _is_year(values[0]))
    return False


def _is_title(line: Line, above: Line) -> bool:
    alone = not any(cell.strip() for cell in above[1])
    note = re.match(r"\s*(?:\(?\w{1,2}\)|\*|notes?\b|source)", line[1][0], re.I)
    return alone and not note and sum(bool(cell.strip()) for cell in line[1]) == 1


def _has_figures(lines: Sequence[Line]) -> bool:
    return any(_is_figure(cell) for _, cells in lines for cell in cells[1:])


def _is_figure(text: str) -> bool:
    return any(c.isdigit() for c in text) and not _is_words(text) and not _is_year(text)


def _is_words(text: str) -> bool:
    return re.search(r"[^\W\d_]{2}", _MONEY.sub("", _LAST_UNIT.sub("", text))) is not None


_LAST_UNIT = re.compile(r"(?<=\d)\s*(?:bps|mn|mm|bn|thousand|million|billion)$", re.I)


def _is_year(text: str) -> bool:
    return re.fullmatch(r"\s*(?:19|20)\d\d\s*", text) is not None
