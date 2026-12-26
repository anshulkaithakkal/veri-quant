from decimal import Decimal
from pathlib import Path

import pytest

from veriquant.source import Source, read_cell, read_source
from veriquant.units import Kind, currency_in, kind_in, money, same_currency, scale_in

INCOME = """\
USD in millions,2022,2023,2024
Revenue,388.4,412.6,431.0
Cost of sales,(240.1),(251.7),(258.6)
Gross profit,148.3,160.9,172.4
Operating income,41.9,47.4,52.6
Net income,29.5,33.8,37.1
"""


def table(tmp_path: Path, text: str, units: str | None = None) -> Source:
    path = tmp_path / "income.csv"
    path.write_text(text, encoding="utf-8")
    return read_source(path, units=units)


# --- cells --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "value", "decimals"),
    [
        ("431.0", "431.0", 1),
        ("1,234,567", "1234567", 0),
        ("(94)", "-94", 0),
        ("-94", "-94", 0),
        ("\u221294", "-94", 0),
        ("+5", "5", 0),
        ("(258.6)", "-258.6", 1),
        ("$ (94)", "-94", 0),
        ("($94)", "-94", 0),
        ("-$94", "-94", 0),
        ("\u20ac431.0", "431.0", 1),
        ("431.0 \u20ac", "431.0", 1),
        ("EUR 431", "431", 0),
        ("$ -7922 ( 7922 )", "-7922", 0),
        ("13.4% ( 13.4 % )", "13.4", 1),
        ("(5.2%)", "-5.2", 1),
        ("(5.2)%", "-5.2", 1),
        ("12.50%", "12.50", 2),
        (".5", ".5", 1),
        ("431.0*", "431.0", 1),
        ("431.0\u00b9", "431.0", 1),
        ("431.0 (1)", "431.0", 1),
        ("(94) (a)", "-94", 0),
        ("431.0 [2]", "431.0", 1),
        ("431.0\u2020", "431.0", 1),
        (" 431.0\u00a0", "431.0", 1),
        ("50 bps", "0.50", 2),
    ],
)
def test_cells_with_a_number(raw: str, value: str, decimals: int) -> None:
    cell = read_cell(raw)
    assert (cell.value, cell.decimals, cell.raw) == (Decimal(value), decimals, raw)
    assert not cell.empty


@pytest.mark.parametrize(
    "raw", ["", "  ", "-", "\u2013", "\u2014", "--", "$ -", "n/a", "N/A", "na", "n.m.", "...", "-%"]
)
def test_an_empty_cell_is_not_zero(raw: str) -> None:
    cell = read_cell(raw)
    assert cell.empty
    assert cell.value is None


@pytest.mark.parametrize(
    "raw",
    [
        "431,0",  # European decimals are not guessed
        "1.234,5",
        "1,2345",
        "1 234",
        "(94",
        "94)",
        "(-94)",
        "--94",
        "94-",
        "12/31/2024",
        "2024 (restated)",
        "3D",
        "1e5",
        "nan",
        "\u0663\u0664",  # Arabic digits
        "$5 \u20ac",
        "431.0 (412.6)",
        "about 5",
        "1.2.3",
        "9" * 40,
    ],
)
def test_a_cell_that_could_mean_something_else_has_no_value(raw: str) -> None:
    cell = read_cell(raw)
    assert cell.value is None
    assert not cell.empty


def test_a_cell_keeps_its_own_unit() -> None:
    assert read_cell("5.2%").kind is Kind.PERCENT
    assert read_cell("2.5x").kind is Kind.RATIO
    assert read_cell("\u00a35.2m").scale == 10**6
    assert read_cell("\u00a35.2m").currency == "GBP"
    assert read_cell("$1,234.50").digits == "1,234.50"
    assert read_cell("(258.6)").digits == "-258.6"


# --- units in labels ----------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "scale"),
    [
        ("USD in millions", 10**6),
        ("(in thousands)", 10**3),
        ("$ million", 10**6),
        ("Revenue ($m)", 10**6),
        ("\u00a3'000", 10**3),
        ("$000", 10**3),
        ("(000s)", 10**3),
        ("\u20acbn", 10**9),
        ("in millions, except per share", 10**6),
        ("Revenue", None),
        ("USD", None),
        ("Customers over $1 million", None),
        ("$ in millions, shares in thousands", None),
        ("Loans (b)", None),  # a footnote mark
        ("Gain in M&A", None),
        ("Loans over $100,000", None),
    ],
)
def test_scale_in_a_label(label: str, scale: int | None) -> None:
    assert scale_in(label) == scale


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("Gross margin (%)", Kind.PERCENT),
        ("% change", Kind.PERCENT),
        ("Gross margin", Kind.PERCENT_UNSTATED),
        ("Diluted earnings per share", Kind.PER_SHARE),
        ("Diluted EPS", Kind.PER_SHARE),
        ("Dividends per common share", Kind.PER_SHARE),
        ("Current ratio", Kind.RATIO),
        ("Headcount", Kind.COUNT),
        ("Number of stores", Kind.COUNT),
        ("Customer deposits", None),
        ("Staff costs", None),
        ("Interest rate swaps", None),
        ("Revenue", None),
    ],
)
def test_kind_in_a_label(label: str, kind: Kind | None) -> None:
    assert kind_in(label) is kind


def test_currencies() -> None:
    assert currency_in("US$ in millions") == "USD"
    assert currency_in("$ in millions (USD)") == "USD"
    assert currency_in("USD and EUR") is None
    assert currency_in("PLNTS") is None
    assert same_currency("$", "CAD") and same_currency(None, "EUR")
    assert not same_currency("$", "EUR") and not same_currency("USD", "CAD")
    assert (money("52.6", "USD"), money("5", "EUR"), money("5", "CHF"), money("5", None)) == (
        "$52.6",
        "\u20ac5",
        "CHF 5",
        "5",
    )


# --- tables -------------------------------------------------------------------


def test_the_sample_table(tmp_path: Path) -> None:
    source = table(tmp_path, INCOME)
    place = source.at(4, 3)
    assert place is not None
    assert (place.source, place.full_name, place.full_heading) == (
        "income",
        "Operating income",
        "2024",
    )
    assert (place.cell.raw, place.line) == ("52.6", 5)
    assert (place.unit.currency, place.unit.scale) == ("USD", 10**6)
    assert place.unit.text == "USD in millions"
    assert source.scale_name == "millions"
    assert len(list(source.places())) == 15


@pytest.mark.parametrize(("row", "column"), [(0, 1), (1, 0), (6, 1), (1, 4), (-1, -1)])
def test_a_cell_that_does_not_exist(tmp_path: Path, row: int, column: int) -> None:
    assert table(tmp_path, INCOME).at(row, column) is None


def test_sections_and_titles(tmp_path: Path) -> None:
    text = (
        "Harbor Tools,,\n(in thousands),,\n\n,2024,2023\nEurope:,,\nRevenue,10,9\nCosts,-,(4)\n"
        "Asia,,\nRevenue,20,18\n,,\nGroup revenue,30,27\n"
    )
    source = table(tmp_path, text)
    assert source.title == "Harbor Tools (in thousands)"
    assert [source.at(row, 1).full_name for row in range(1, 5)] == [
        "Europe > Revenue",
        "Europe > Costs",
        "Asia > Revenue",
        "Group revenue",
    ]
    assert source.at(1, 1).line == 6
    assert source.at(1, 1).unit.scale == 1000
    assert source.at(2, 1).cell.empty  # a dash is a figure's place, not a section


def test_a_table_with_one_year_keeps_its_first_row(tmp_path: Path) -> None:
    source = table(tmp_path, ",2024\nRevenue,431.0\nCosts,258.6\n")
    assert source.headings == ("2024",)
    assert [row.name for row in source.rows] == ["Revenue", "Costs"]


def test_a_table_without_headings_keeps_its_first_row(tmp_path: Path) -> None:
    source = table(tmp_path, "Revenue,431.0,412.6\nCosts,258.6,251.7\n")
    assert [row.name for row in source.rows] == ["Revenue", "Costs"]
    assert source.at(1, 2).full_heading == "column 2"


def test_two_heading_rows_are_joined(tmp_path: Path) -> None:
    text = "USD,Three months ended,,Year ended,\n,2024,2023,2024,2023\nRevenue,1,2,3,4\n"
    source = table(tmp_path, text)
    assert source.headings == (
        "Three months ended 2024",
        "Three months ended 2023",
        "Year ended 2024",
        "Year ended 2023",
    )
    units = table(tmp_path, ",2024,2023\n,$m,$m\nRevenue,1,2\n")
    assert units.at(1, 1).unit.scale == 10**6


@pytest.mark.parametrize(
    ("row", "units", "scale", "kind"),
    [
        ("Revenue,5", None, 10**6, Kind.AMOUNT),
        ("Revenue (in thousands),5", None, 10**3, Kind.AMOUNT),
        ("Revenue,5bn", None, 10**9, Kind.AMOUNT),
        ("Revenue,5", "billions", 10**6, Kind.AMOUNT),  # the table wins over --units
        ("Diluted EPS,2.15", None, 1, Kind.PER_SHARE),
        ("Gross margin,40.0%", None, 1, Kind.PERCENT),
        ("Gross margin,40.0", None, 1, Kind.PERCENT_UNSTATED),
        ("Margin loans,$5", None, 10**6, Kind.AMOUNT),
        ("Headcount,1250", None, 1, Kind.COUNT),
        ("Diluted shares,120.4", None, None, Kind.AMOUNT),
        ("Diluted shares (in millions),120.4", None, 10**6, Kind.AMOUNT),
    ],
)
def test_where_a_unit_comes_from(
    tmp_path: Path, row: str, units: str | None, scale: int | None, kind: Kind
) -> None:
    place = table(tmp_path, f"USD in millions,2024\n{row}\n", units).at(1, 1)
    assert (place.unit.scale, place.unit.kind) == (scale, kind)


def test_no_unit_anywhere(tmp_path: Path) -> None:
    text = "Item,2024\nRevenue,431.0\nStores,12\n"
    assert table(tmp_path, text).at(1, 1).unit.scale is None
    given = table(tmp_path, text, "millions")
    assert given.at(1, 1).unit.scale == 10**6
    assert given.at(1, 1).unit.text == "millions, from --units"
    assert table(tmp_path, text).at(2, 1).unit.scale == 1
    assert given.at(2, 1).unit.scale is None  # do the millions cover stores?
    assert table(tmp_path, text, "ones").at(2, 1).unit.scale == 1


def test_a_percent_change_column_is_a_percentage_in_every_row(tmp_path: Path) -> None:
    source = table(tmp_path, "USD in millions,2024,% change\nEPS,2.15,4.5\nRevenue,431,4.5\n")
    assert source.at(1, 2).unit.kind is source.at(2, 2).unit.kind is Kind.PERCENT
    assert source.at(1, 1).unit.kind is Kind.PER_SHARE


def test_windows_1252_and_byte_order_marks(tmp_path: Path) -> None:
    path = tmp_path / "t.csv"
    path.write_bytes("\u20ac in millions,2024\nCaf\u00e9,5\n".encode("cp1252"))
    assert read_source(path).at(1, 1).name == "Caf\u00e9"
    assert read_source(path).at(1, 1).unit.currency == "EUR"
    path.write_bytes("Item,2024\nCaf\u00e9,5\n".encode("utf-8-sig"))
    assert read_source(path).title == "Item"


def test_a_cell_over_two_lines_keeps_the_line_numbers(tmp_path: Path) -> None:
    source = table(tmp_path, 'Item,2024\n"Revenue,\nnet",5\nCosts,4\n')
    assert [row.line for row in source.rows] == [2, 4]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "is empty"),
        (b"\n , \n", "is empty"),
        (b"Revenue\nCosts\n", "only one column"),
        (b"Item;2024\nRevenue;431\n", "only one column"),
        (b"Item;2024;2023\nRevenue;431,0;412,6\n", "not separated by commas"),
        (b"Item,2024\n", "no rows with figures"),
        (b'Item,2024\n"Revenue,5\nCosts,4\n', "line 2"),
        ("Item,2024\nRevenue,5\n".encode("utf-16"), "save it as UTF-8"),
        (b"Item,2024\nRev\x81enue,5\n", "cannot read the text"),
    ],
)
def test_files_that_cannot_be_read(tmp_path: Path, data: bytes, message: str) -> None:
    path = tmp_path / "bad.csv"
    path.write_bytes(data)
    with pytest.raises(ValueError, match=message):
        read_source(path)


def test_footnotes(tmp_path: Path) -> None:
    table = (
        "x,2024\n(a) Leases of all kinds,\nDepots (1),5\nYards*,6\n(1) Includes one small yard,\n"
    )
    path = tmp_path / "a.csv"
    path.write_text(table + "* Not all of them are open,\n", encoding="utf-8")
    depots, yards = read_source(path).places()
    assert depots.section == yards.section == "(a) Leases of all kinds"
    assert (depots.note, yards.note) == (
        "(1) Includes one small yard",
        "* Not all of them are open",
    )
