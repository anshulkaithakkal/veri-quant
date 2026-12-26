"""Excel workbooks as sources."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from test_check import entry
from test_report import offline  # noqa: F401
from veriquant import cli
from veriquant.excel import number_text
from veriquant.library import sources_from

MONEY = '_($* #,##0.0_);_($* (#,##0.0);_($* "-"??_);_(@_)'


def book(path: Path, **sheets: list[list[Any]]) -> Path:
    """A value may be a pair of the value and its number format."""
    made = Workbook()
    made.remove(made.active)
    for name, rows in sheets.items():
        sheet = made.create_sheet(name.replace("_", " "))
        for r, row in enumerate(rows, 1):
            for c, value in enumerate(row, 1):
                cell = sheet.cell(r, c)
                if isinstance(value, tuple):
                    cell.value, cell.number_format = value
                else:
                    cell.value = value
    made.save(path)
    return path


INCOME = [
    ["USD in millions", 2023, 2024],
    ["Revenue", (412.6, MONEY), (431.0381, MONEY)],
    ["Cost of sales", (-251.7, MONEY), (-258.6, MONEY)],
    ["Gross margin", (0.39, "0.0%"), (0.4, "0.0%")],
]


@pytest.mark.parametrize(
    ("value", "number_format", "text"),
    [
        (431, "General", "431"),
        (0.1 + 0.2, "General", "0.3"),
        (2024, "General", "2024"),
        (2024, "0", "2024"),
        (1234567, "#,##0", "1,234,567"),
        (1234.5678, "#,##0", "1,234.57"),
        (214.5873, "0.0", "214.587"),
        (12, "0.0", "12.0"),
        (0.0629024, "0.0%", "6.29%"),
        (0.5, "0%", "50%"),
        (-258.6, MONEY, "-$258.6"),
        (431, '"$"#,##0.0', "$431.0"),
        (431, "[$\u20ac-407] #,##0.00", "\u20ac431.00"),
        (431, "[$USD] #,##0", "USD 431"),
        (-5, "#,##0;[Red](#,##0)", "-5"),
        (214600000, "#,##0.0,,", "214.6"),
        (214600000, '0.0,,"M"', "214.6M"),
        (214600000, '$#,##0.0,,"M"', "$214.6M"),
        (7500, "#,##0,", "7.5"),
        (1.85, '0.0"x"', "1.85x"),
        (0.00001, "0.0", "0.0"),
        (-0.00001, "0.0", "0.0"),
        (1e15, "0.00E+00", "1000000000000000"),
        (0, "#,##0", "0"),
    ],
)
def test_numbers_are_written_as_excel_shows_them(
    value: float, number_format: str, text: str
) -> None:
    assert number_text(value, number_format) == text


def test_a_sheet_is_read_like_a_csv_table(tmp_path: Path) -> None:
    (source,) = sources_from([str(book(tmp_path / "income.xlsx", Sheet1=INCOME))]).sources
    assert (source.name, source.title, source.headings) == (
        "income",
        "USD in millions",
        ("2023", "2024"),
    )
    place = source.at(1, 2)
    assert (place.name, place.heading, place.cell.raw, place.cell_name) == (
        "Revenue",
        "2024",
        "$431.038",
        "Sheet1!C2",
    )
    assert place.unit.scale == 10**6
    assert source.at(3, 2).cell.raw == "40.0%"


def test_every_visible_sheet_is_a_source(tmp_path: Path) -> None:
    path = tmp_path / "pack.xlsx"
    book(path, Income=INCOME, Notes=[["Prepared by finance"]], Q2_Rail=INCOME, Old=INCOME)
    from openpyxl import load_workbook

    made = load_workbook(path)
    made["Old"].sheet_state = "hidden"
    made.save(path)
    library = sources_from([str(path)])
    assert [source.name for source in library.sources] == ["pack/Income", "pack/Q2 Rail"]
    assert library.sources[1].title == "Q2 Rail: USD in millions"
    assert library.sources[1].at(1, 1).cell_name == "'Q2 Rail'!B2"
    assert library.notices == ("pack.xlsx: hidden sheets were not read: Old",)
    (only,) = sources_from([f"rail={path}#q2 rail"]).sources
    assert only.name == "rail"
    assert sources_from([f"{path}#Old"]).sources[0].sheet == "Old"
    with pytest.raises(ValueError, match="no sheet 'Costs', only Income, Notes, Q2 Rail, Old"):
        sources_from([f"{path}#Costs"])
    with pytest.raises(ValueError, match="no table with figures in sheet 'Notes'"):
        sources_from([f"{path}#Notes"])


def test_tables_below_and_beside_each_other(tmp_path: Path) -> None:
    rows = [
        ["Income (USD in millions)"],
        [],
        [None, 2023, 2024, None, "Staff", 2023, 2024],
        ["Revenue", 412.6, 431.0, None, "Drivers", 410, 425],
        [None, None, None, None, "Office", 90, 88],
        ["Operating costs"],
        ["Fuel", 88.1, 79.4],
        [],
        ["Net income", 33.8, 37.1],
        ["(1) Restated for the sale of the port business"],
        [],
        ["Rail segment"],
        ["USD in thousands", 2023, 2024],
        ["Revenue", 71000, 78400],
    ]
    path = book(tmp_path / "book.xlsx", Data=rows)
    first, second, staff = sources_from([str(path)]).sources
    assert [first.name, second.name, staff.name] == [
        "book/Data table 1",
        "book/Data table 2",
        "book/Data table 3",
    ]
    assert [row.name for row in first.rows] == ["Revenue", "Fuel", "Net income"]
    assert second.title == "Data: Rail segment USD in thousands"
    assert (second.at(1, 2).cell_name, second.at(1, 2).unit.scale) == ("Data!C14", 1000)
    assert (staff.at(1, 2).name, staff.at(1, 2).cell_name) == ("Drivers", "Data!G4")


def test_dates_and_an_empty_first_column(tmp_path: Path) -> None:
    rows = [
        [],
        [
            None,
            "USD in millions",
            (date(2024, 6, 30), "mmm d, yyyy"),
            (date(2024, 3, 31), "mmm-yy"),
        ],
        [None, "Net debt", 310.0, 298.4],
    ]
    (source,) = sources_from([str(book(tmp_path / "debt.xlsx", Sheet1=rows))]).sources
    assert source.headings == ("June 30, 2024", "March 2024")
    assert source.at(1, 1).cell_name == "Sheet1!C3"


def test_a_formula_without_a_result_is_refused(tmp_path: Path) -> None:
    rows = [["USD in millions", 2024], ["Revenue", 431.0], ["Double", "=B2*2"]]
    path = book(tmp_path / "made.xlsx", Sheet1=rows, Other=INCOME)
    with pytest.raises(ValueError, match=r"1 formula without a saved result, the first in B3"):
        sources_from([str(path)])
    assert len(sources_from([f"{path}#Other"]).sources) == 1


@pytest.mark.parametrize("data", [b"", b"not a workbook", b"PK\x05\x06" + b"\0" * 18])
def test_a_file_that_is_not_a_workbook(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "bad.xlsx"
    path.write_bytes(data)
    with pytest.raises(ValueError, match="cannot be read as Excel"):
        sources_from([str(path)])


def test_a_check_against_a_workbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    path = book(tmp_path / "pack.xlsx", Income=INCOME, Rail=INCOME)
    (tmp_path / "memo.md").write_text("Revenue was $431.0 million in 2024.", encoding="utf-8")
    base = ["check", "memo.md", "--source", "pack.xlsx#Income"]
    assert cli.main([*base, "--prepare", "job"]) == 0
    reply = json.dumps({"figures": [entry(1, "$431.0 million", "A1.2")]})
    (tmp_path / "job" / "reply-1.json").write_text(reply, encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["check", "--finish", "job"]) == 0
    assert "[Income!C2]" in (capsys.readouterr().out)
    path.write_bytes(path.read_bytes() + b"\0")
    assert cli.main(["check", "--finish", "job"]) == 1
    assert "pack.xlsx has changed" in capsys.readouterr().err
