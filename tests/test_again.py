"""A check after an edit: what may keep its answer, and what must be asked again."""

import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_check import entry
from veriquant import cli, report
from veriquant.claims import Finding
from veriquant.memo import contexts, read_memo

MEMO = """# Marlow Outdoor: November 2026

Revenue for November was £4,466k. Payroll was £812k.

## Shops

All figures are in pounds unless stated.

The shops had a hard month. Retail sales were £2,314k. The budget was £2,450k. Rent was £140k.

Key figures in £000:

| Item | Actual | Budget |
|---|---|---|
| Online | 964 | 900 |
| Wholesale | 1,188 | 1,100 |

## Cash

At the end of November, cash was £581k. Loans stood at £300k.

- Trade debtors were £720k.
- Stock was £655k.
"""
SOURCE = """GBP'000,Nov 2026 Actual,Nov 2026 Budget
Revenue,4466,4450
Payroll,812,800
Retail sales,2314,2450
Rent,140,140
Online,964,900
Wholesale,1188,1100
Cash,581,600
Loans,300,300
Trade debtors,720,700
Stock,655,640
"""
CELLS = {
    "£4,466k": "A1.1",
    "£812k": "A2.1",
    "£2,314k": "A3.1",
    "£2,450k": "A3.2",
    "£140k": "A4.1",
    "964": "A5.1",
    "900": "A5.2",
    "1,188": "A6.1",
    "1,100": "A6.2",
    "£581k": "A7.1",
    "£300k": "A8.1",
    "£720k": "A9.1",
    "£655k": "A10.1",
}


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write(tmp_path / "accounts.csv", SOURCE)
    write(tmp_path / "memo.md", MEMO)
    assert cli.main(["check", "--prepare", "job-1", "memo.md", "--source", "accounts.csv"]) == 0
    answer(tmp_path / "job-1", MEMO)
    assert cli.main(["check", "--finish", "job-1"]) == 0
    return tmp_path


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def answer(job: Path, memo: str, cells: dict[str, str] = CELLS) -> None:
    """Reply to all that is asked, with the cell for each number."""
    asked = set(asked_in(job))
    numbers = [n for n in read_memo(memo).checked if n.id in asked]
    figures = [entry(n.id, n.text, cells.get(n.text, "A1.1")) for n in numbers]
    write(job / "reply-1.json", json.dumps({"figures": figures}))


def asked_in(job: Path) -> list[int]:
    if not (job / "questions.md").exists():
        return []
    text = (job / "questions.md").read_text(encoding="utf-8")
    return [int(found) for found in re.findall(r"^(\d+) \| line", text, re.M)]


def again(folder: Path, memo: str | None = None, source: str | None = None) -> set[str]:
    """The numbers that are asked again after an edit."""
    if memo is not None:
        write(folder / "memo.md", memo)
    if source is not None:
        write(folder / "accounts.csv", source)
    assert cli.main(["check", "--again", "job-1"]) == 0
    asked = set(asked_in(folder / "job-2"))
    text = (folder / "memo.md").read_text(encoding="utf-8")
    return {number.text for number in read_memo(text).checked if number.id in asked}


def test_nothing_changed(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert again(folder) == set()
    assert "Nothing has changed" in capsys.readouterr().out
    assert not (folder / "job-2").exists()


ALL = set(CELLS)
TOP = {"£4,466k", "£812k"}
SHOPS = {"£2,314k", "£2,450k", "£140k", "964", "900", "1,188", "1,100"}
CASH = {"£581k", "£300k", "£720k", "£655k"}


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # another figure: its own sentence, and the ones next to it
        ("Payroll was £812k", "Payroll was £813k", {"£4,466k", "£813k"}),
        ("cash was £581k", "cash was £582k", {"£582k", "£300k"}),
        ("| Online | 964 |", "| Online | 965 |", {"965", "900"}),
        # other words: all that stands under the same heading
        ("Loans stood at", "Loans still stood at", CASH),
        ("The shops had", "The stands had", SHOPS),
        ("Key figures in £000", "Key figures in £m", SHOPS),
        ("| Item | Actual | Budget |", "| Item | Actual | Forecast |", SHOPS),
        ("| Online |", "| Web |", SHOPS),
        ("## Shops", "## Stands", SHOPS),
        ("## Shops", "## 2. Shops compared with last year", SHOPS),
        ("At the end of November", "At the end of October", CASH),
        # a line further down in the section, or under the table
        ("- Stock was £655k.\n", "- Stock was £655k.\n- Each is against last year.\n", ALL),
        ("| 1,188 | 1,100 |\n", "| 1,188 | 1,100 |\n\nAfter central costs.\n", SHOPS),
        # the title, the opening, and a sentence about figures elsewhere
        ("November 2026\n", "October 2026\n", ALL),
        ("in pounds unless stated", "in dollars unless stated", ALL),
        ("Revenue for", "The Leeds shop is left out throughout. Revenue for", ALL),
        ("Rent was", "Unless I say otherwise, I compare with last year. Rent was", ALL),
        ("Rent was", "This note leaves out £5k of late invoices. Rent was", ALL | {"£5k"}),
        ("Rent was", "Online is not in any of the totals above. Rent was", ALL),
    ],
)
def test_an_edit_reopens_what_it_may_change(
    folder: Path, old: str, new: str, asked: set[str]
) -> None:
    assert MEMO.count(old) == 1
    assert again(folder, MEMO.replace(old, new)) == asked


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        ("Rent,140,140", "Rent,141,140", {"£140k"}),
        # "ahead of budget" rests on the budget, whichever cell the answer names
        ("Online,964,900", "Online,964,901", {"964", "900"}),
        # a note under the table
        ("Stock,655,640\n", "Stock,655,640\nStock excludes the Leeds depot,,\n", ALL),
        # another row, name or title: another figure may fit better now
        ("Rent,140,140", "Rent,140,140\nRent of shops,99,99", ALL),
        ("Rent,140,140", "Rent and rates,140,140", ALL),
        ("Nov 2026 Actual", "Oct 2026 Actual", ALL),
        ("GBP'000", "GBP m", ALL),
    ],
)
def test_a_changed_source_reopens_what_rests_on_it(
    folder: Path, old: str, new: str, asked: set[str]
) -> None:
    assert again(folder, source=SOURCE.replace(old, new)) == asked


TWO = """# Notes

Rent was £140k.

There were 212 people.
"""


@pytest.mark.parametrize(
    ("people", "asked"),
    [
        ("Measure,Nov 2026\nPeople,212\nSites,8\n", {"£140k"}),  # another cell of the rent row
        ("Measure,Nov 2026\nPeople,212\nDepots,7\n", set()),
        ("Measure,Nov 2026\nPeople,212\nRent of depots,140\n", {"212", "£140k"}),
        ("Measure,Nov 2026\nPeople,212\nSites,7\nDepots,2\n", {"212"}),
    ],
)
def test_a_change_in_one_table_of_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, people: str, asked: set[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write(tmp_path / "memo.md", TWO)
    write(tmp_path / "accounts.csv", SOURCE)
    write(tmp_path / "people.csv", "Measure,Nov 2026\nPeople,212\nSites,7\n")
    base = ["memo.md", "--source", "accounts.csv", "--source", "people.csv"]
    assert cli.main(["check", "--prepare", "job-1", *base]) == 0
    answer(tmp_path / "job-1", TWO, {"£140k": "A4.1", "212": "B1.1"})
    if "Sites,8" in people:  # the budget for rent changes, in the other table
        write(tmp_path / "accounts.csv", SOURCE.replace("Rent,140,140", "Rent,140,150"))
        people = people.replace("Sites,8", "Sites,7")
    if "Depots,7" in people:
        people = people.replace("Depots,7", "Sites,9")
    write(tmp_path / "people.csv", people)
    assert cli.main(["check", "--again", "job-1"]) == 0
    found = set(asked_in(tmp_path / "job-2"))
    assert {n.text for n in read_memo(TWO).checked if n.id in found} == asked


def test_text_that_only_moves_is_not_asked_again(folder: Path) -> None:
    parts = MEMO.split("## ")
    assert again(folder, "## ".join([parts[0], parts[2] + "\n", parts[1]])) == set()
    assert not (folder / "job-2" / "questions.md").exists()


def test_the_report_after_an_edit(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edited = MEMO.replace("Payroll was £812k", "Payroll was £821k")
    again(folder, edited)
    out = capsys.readouterr().out
    assert "2 numbers are asked again and 11 keep their earlier answer. Nothing was sent." in out
    assert cli.main(["check", "--finish", "job-2"]) == 1  # not answered yet
    answer(folder / "job-2", edited, CELLS | {"£821k": "A2.1"})
    capsys.readouterr()
    assert cli.main(["check", "--finish", "job-2"]) == 3
    out = capsys.readouterr().out
    assert "SINCE job-1: 2 numbers were asked again" in out
    assert "   Line 3: £4,466k is proven\n   Line 3: £821k can't be proven" in out
    assert "12 proven" in out
    # and once more, from the second check
    write(folder / "memo.md", MEMO)
    assert cli.main(["check", "--again", "job-2"]) == 0
    assert len(asked_in(folder / "job-3")) == 2


def test_a_kept_answer_is_compared_again(folder: Path) -> None:
    """Even if the folder was tampered with, a figure that does not match is not proven."""
    again(folder, MEMO.replace("Stock was", "Inventory was"))
    record = json.loads((folder / "job-2" / "check.json").read_text(encoding="utf-8"))
    kept = {figure["number"]: figure for figure in record["kept"]["figures"]}
    kept["£812k"]["calculation"] = "A2.2"
    kept["£812k"]["evidence"] = [{"address": "A2.2", "quote": ""}]
    write(folder / "job-2" / "check.json", json.dumps(record))
    answer(folder / "job-2", (folder / "memo.md").read_text(encoding="utf-8"))
    assert cli.main(["check", "--finish", "job-2"]) in (3, 4)


def test_a_new_draft_in_another_file(folder: Path) -> None:
    write(folder / "memo v2.md", MEMO.replace("Loans stood", "Our loans stood"))
    assert cli.main(["check", "--again", "job-1", "memo v2.md"]) == 0
    assert len(asked_in(folder / "job-2")) == 4


def test_a_check_that_was_never_answered(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / "job-1" / "reply-1.json").unlink()
    write(folder / "memo.md", MEMO + "\nMore.\n")
    assert cli.main(["check", "--again", "job-1"]) == 1
    assert "nothing has been answered" in capsys.readouterr().err


def test_what_was_not_proven_is_asked_again_with_a_new_source(folder: Path) -> None:
    (folder / "job-2").mkdir()  # the next free name is taken
    write(folder / "memo.md", MEMO.replace("Rent was £140k", "Rent was £150k"))
    base = ["memo.md", "--source", "accounts.csv"]
    assert cli.main(["check", "--prepare", "first", *base]) == 0
    text = (folder / "memo.md").read_text(encoding="utf-8")
    answer(folder / "first", text, CELLS | {"£150k": "A4.1"})
    write(folder / "accounts.csv", SOURCE.replace("Stock,655", "Stock,656"))
    assert cli.main(["check", "--again", "first"]) == 0
    asked = set(asked_in(folder / "first-2"))
    assert {n.text for n in read_memo(text).checked if n.id in asked} == {"£150k", "£655k"}


def long_memo() -> tuple[list[str], str]:
    """100 sentences in paragraphs of five, each about a row of its own."""
    names = [f"{first} {second}" for first in FIRST for second in SECOND]
    rows = [f"{name},{1000 + 7 * i},{900 + 3 * i}" for i, name in enumerate(names)]
    return names, "GBP,Nov 2026 Actual,Nov 2026 Budget\n" + "\n".join(rows) + "\n"


FIRST = ("Alder", "Birch", "Cedar", "Hazel", "Maple", "Rowan", "Aspen", "Willow", "Linden", "Fir")
SECOND = ("sales", "wages", "rent", "travel", "repairs", "hosting", "legal", "audit", "fuel", "tax")


def test_a_hundred_sentences(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pass mark of the plan: exactly the affected numbers, within 10 seconds."""
    monkeypatch.chdir(tmp_path)
    names, source = long_memo()
    said = [f"{name} came to £{1000 + 7 * i:,}." for i, name in enumerate(names)]

    def memo(sentences: list[str]) -> str:
        parts = [" ".join(sentences[i : i + 5]) for i in range(0, 100, 5)]
        return "# November 2026\n\n" + "\n\n".join(parts) + "\n"

    write(tmp_path / "memo.md", memo(said))
    write(tmp_path / "accounts.csv", source)
    base = ["memo.md", "--source", "accounts.csv"]
    assert cli.main(["check", "--prepare", "job-1", *base]) == 0
    cells = {f"£{1000 + 7 * i:,}": f"A{i + 1}.1" for i in range(100)}
    for part, start in enumerate(range(0, 100, 15), 1):
        numbers = read_memo(memo(said)).checked[start : start + 15]
        figures = [entry(n.id, n.text, cells[n.text]) for n in numbers]
        write(tmp_path / "job-1" / f"reply-{part}.json", json.dumps({"figures": figures}))
    assert cli.main(["check", "--finish", "job-1"]) == 3  # 0 but for the unit, which is assumed
    assert "100 proven (100 with an assumed unit)" in capsys.readouterr().out
    # sentences 12, 57 and 90 get another figure, and the cell of sentence 33 changes
    for i in (12, 57, 90):
        said[i] = said[i].replace("came to £", "came to £9")
    write(tmp_path / "memo.md", memo(said))
    write(tmp_path / "accounts.csv", source.replace(f"{names[33]},1231", f"{names[33]},1232"))
    start = time.perf_counter()
    assert cli.main(["check", "--again", "job-1"]) == 0
    assert time.perf_counter() - start < 10
    ids = [n.id for n in read_memo(memo(said)).checked]
    affected = {11, 12, 13, 56, 57, 58, 89, 90, 91, 33}
    assert {ids.index(i) for i in asked_in(tmp_path / "job-2")} == affected


REASONS = """# November

Income was £645k, helped by strong legacy income.

Wages were £15k over budget and took 38% of sales.

Rent was £140k.
"""
LEDGER = """Item (£000),Actual,Budget,Variance
Income,645,580,65
Legacies,138,60,78
Wages,412,397,15
Rent,140,140,0
Repairs,20,20,0
"""


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # the sentence names the row, though the answer points to another one
        ("Legacies,138,60,78", "Legacies,38,60,-22", {"£645k", "£15k", "38%"}),
        # both numbers of the sentence, though the ratio sheet was not updated
        ("Wages,412,397,15", "Wages,440,397,43", {"£645k", "£15k", "38%"}),
        # and the reasons and comparisons taken from the same table, whatever row they rest on
        ("Rent,140,140,0", "Rent,140,141,-1", {"£645k", "£15k", "38%", "£140k"}),
        ("Repairs,20,20,0", "Repairs,21,20,1", {"£645k", "£15k", "38%"}),
    ],
)
def test_a_row_that_the_sentence_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old: str, new: str, asked: set[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write(tmp_path / "memo.md", REASONS)
    write(tmp_path / "ledger.csv", LEDGER)
    write(tmp_path / "ratios.csv", "Ratio,Nov 2026\nWages as % of sales,38\n")
    base = ["memo.md", "--source", "ledger.csv", "--source", "ratios.csv"]
    assert cli.main(["check", "--prepare", "job-1", *base]) == 0
    cells = {"£645k": "A1.1", "£15k": "A3.3", "38%": "B1.1", "£140k": "A4.1"}
    answer(tmp_path / "job-1", REASONS, cells)
    assert LEDGER.count(old) == 1
    write(tmp_path / "ledger.csv", LEDGER.replace(old, new))
    assert cli.main(["check", "--again", "job-1"]) == 0
    found = set(asked_in(tmp_path / "job-2"))
    assert {n.text for n in read_memo(REASONS).checked if n.id in found} == asked


def test_the_list_of_new_results_names_each_kind() -> None:
    number = read_memo("Rent was £140k.\n").checked[0]

    def state(**kind: object) -> str:
        return report._state(SimpleNamespace(number=number, **kind))  # type: ignore[arg-type]

    unproven = {"status": Finding.CANT_PROVE, "suspected": False, "only_wording": False}
    assert state(**unproven) == "can't be proven"
    assert state(**unproven | {"suspected": True}) == "looks wrong"
    assert "wording is not confirmed" in state(**unproven | {"only_wording": True})


def test_a_deleted_paragraph_reopens_only_its_section(folder: Path) -> None:
    text = "\n\nThe amount owed for rent was £140k."
    memo = MEMO.rstrip() + "\n\n## Debts\n\nThe amount owed for rent was £140k.\n"
    before, after = contexts(read_memo(memo)), contexts(read_memo(memo.replace(text, "")))
    assert set(after.values()) <= set(before.values())
