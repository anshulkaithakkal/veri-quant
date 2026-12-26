"""Rules that let more right numbers through, each next to the wrong ones it must still stop.

In every case here the model says "supported" and "same", so only code can object.
"""

from pathlib import Path
from typing import Any

import pytest

from test_check import entry, judge_one, make_library, outcome
from veriquant import report
from veriquant.check import Check, answers_from, judge
from veriquant.library import Library
from veriquant.memo import read_memo

PROVEN = ("proven", None)


def judge_all(memo: str, library: Library, *cells: str, **other: Any) -> Check:
    """Check a memo with several numbers, each with one cell."""
    numbers = [number for number in read_memo(memo).checked if number.value is not None]
    figures = [
        entry(number.id, number.text, cell, **other)
        for number, cell in zip(numbers, cells, strict=True)
    ]
    return judge(memo, library, answers_from([{"figures": figures}], memo))


# --- 1. tables that state no unit ---------------------------------------------

BARE = ",2024,2023\nRevenue,5692,5120\nNet income,614,580\nRetail sites,294,301\n"


def test_a_unit_that_all_figures_agree_on_is_assumed_and_shown(tmp_path: Path) -> None:
    library = make_library(tmp_path, page2=BARE)
    memo = "Revenue was $5.7 billion in 2024. Net income was $614 million in 2024."
    done = judge_all(memo, library, "A1.1", "A2.1")
    assert [(r.status.value, r.assumes_unit) for r in done.results] == [
        ("proven", "USD millions"),
        ("proven", "USD millions"),
    ]
    assert not report.all_proven(done)
    assert report.exit_code(done) == 3
    text = report.text(done, "memo.md", "")
    line = "page2.csv states no unit. 2 figures assume USD millions. Confirm with --units millions."
    assert text.splitlines()[2] == line
    data = report.as_json(done, None, "", "", 0)
    assert data["assumptions"][0]["unit"] == "USD millions"
    assert data["all_proven"] is False
    # Once the user has confirmed it, nothing is open.
    done = judge_all(memo, make_library(tmp_path, "millions", page2=BARE), "A1.1", "A2.1")
    assert report.exit_code(done) == 0


def test_one_figure_off_by_a_thousand_stops_the_assumption(tmp_path: Path) -> None:
    library = make_library(tmp_path, page2=BARE)
    memo = "Revenue was $5.7 billion in 2024. Net income was $614 billion in 2024."
    done = judge_all(memo, library, "A1.1", "A2.1")
    assert {outcome(result) for result in done.results} == {("cant_prove", "unit_unknown")}
    assert "millions (line 1), billions (line 1)" in done.results[0].reason
    assert not done.assumptions


def test_an_assumed_unit_must_fit_the_other_tables(tmp_path: Path) -> None:
    other = "USD in millions,2024\nCash,88.0\n"
    library = make_library(tmp_path, page2=BARE, page3=other)
    result = judge_one("Net income was $614 billion in 2024.", library, "A2.1")
    assert outcome(result) == ("cant_prove", "unit_unknown")
    assert "other tables use millions" in result.reason
    result = judge_one("Net income was $614 million in 2024.", library, "A2.1")
    assert outcome(result) == PROVEN


@pytest.mark.parametrize(
    ("memo", "cell", "code"),
    [
        ("Net income was $614 million in 2023.", "A2.1", "wrong_period"),
        ("Net income was $5,692 million in 2024.", "A1.1", "wrong_measure"),
        ("Net income was $615.5 million in 2024.", "A2.1", "disagree"),
    ],
)
def test_an_assumed_unit_does_not_excuse_other_mistakes(
    tmp_path: Path, memo: str, cell: str, code: str
) -> None:
    assert outcome(judge_one(memo, make_library(tmp_path, page2=BARE), cell)) == (
        "cant_prove",
        code,
    )


@pytest.mark.parametrize("top", ["", "USD in millions"])
def test_counts_need_no_unit(tmp_path: Path, top: str) -> None:
    table = f"{top},2024\nOwned retail sites,294\nSite revenue,310\n"
    library = make_library(tmp_path, page=table)
    result = judge_one("We ran 294 owned retail sites in 2024.", library, "A1.1")
    assert (outcome(result), result.assumes_unit) == (PROVEN, "")
    assert outcome(judge_one("We ran 294,000 owned retail sites in 2024.", library, "A1.1")) != (
        PROVEN
    )
    # Money by site is not a number of sites.
    if top:
        result = judge_one("We ran 310 revenue sites in 2024.", library, "A2.1")
        assert outcome(result)[0] == "cant_prove"


def test_an_index_needs_no_unit(tmp_path: Path) -> None:
    table = ",2022,2023,2024\nAlder Freight,100.0,111.8,124.3\nTransport index,100.0,104.0,109.5\n"
    library = make_library(tmp_path, returns=table)
    memo = "An investment of the Alder Freight kind stood at $124.3 in 2024."
    result = judge_one(memo, library, "A1.3")
    assert (outcome(result), result.assumes_unit) == (PROVEN, "")
    given = {"calculation": "subtract(A1.3, A1.1)"}
    memo = "Alder Freight gained 24.3 points from 2022 to 2024."
    assert outcome(judge_one(memo, library, "A1.3", "A1.1", **given)) == PROVEN
    memo = "Alder Freight gained 24.3 percentage points from 2022 to 2024."
    assert outcome(judge_one(memo, library, "A1.3", "A1.1", **given))[1] == "not_comparable"
    memo = "Alder Freight lost 24.3 points from 2022 to 2024, a fall of 24.3 points."
    assert judge_all(memo, library, "A1.3", "A1.3", **given).results[0].status.value != "proven"


def test_a_page_may_state_the_unit_of_a_table(tmp_path: Path) -> None:
    table = "Leases by region,2024\nNorth,41\nSouth,29\n"
    memo = "Leases in the North region were $41 million in 2024."
    page = "# Page 9\n\nLeases by region (USD in millions)\n\nCash was $5 thousand.\n"
    result = judge_one(memo, make_library(tmp_path, a=table, b=page), "A1.1")
    assert (outcome(result), result.assumes_unit) == (PROVEN, "")
    # A unit elsewhere on the page may belong to another table.
    page = "# Page 9\n\nLeases by region\n\nMore words.\n\nSales (USD in thousands)\n"
    result = judge_one(memo, make_library(tmp_path, a=table, b=page), "A1.1")
    assert result.assumes_unit == "USD millions"


# --- 2. what the source calls it ----------------------------------------------

DEBT = """\
Debt by type (USD in millions),2024,2023
Term loans,120.0,131.0
Net debt,96.0,88.0
Gross debt,150.0,149.0
Total,270.0,280.0
"""


def test_a_general_name_is_no_conflict(tmp_path: Path) -> None:
    library = make_library(tmp_path, debt=DEBT)
    result = judge_one("Debt of all types was $270.0 million in 2024.", library, "A4.1")
    assert outcome(result) == PROVEN
    # The reader sees what the source calls it.
    done = judge_all("Debt was $270.0 million in 2024.", library, "A4.1")
    text = report.text(done, "memo.md", "")
    assert "debt > Total > 2024 = 270.0" in text
    assert "Debt by type" in text


@pytest.mark.parametrize(
    ("memo", "cell"),
    [
        ("Inventories were $270.0 million in 2024.", "A4.1"),  # the table is about debt
        ("Debt was $96.0 million in 2024.", "A2.1"),  # net debt
        ("Debt was $150.0 million in 2024.", "A3.1"),  # gross debt
        ("Net debt was $120.0 million in 2024.", "A1.1"),
        ("Inventories were $120.0 million in 2024.", "A1.1"),
    ],
)
def test_another_name_is_a_conflict(tmp_path: Path, memo: str, cell: str) -> None:
    result = judge_one(memo, make_library(tmp_path, debt=DEBT), cell)
    assert outcome(result) == ("cant_prove", "wrong_measure")


def test_averages(tmp_path: Path) -> None:
    table = (
        "USD in millions,2024\nAverage loans,410.0\nLoans at year-end,432.0\n"
        "Average loan rate %,5.1\nLoan rate at year-end %,5.6\n"
    )
    library = make_library(tmp_path, loans=table)
    for memo, cell in (("Loans were $410.0 million.", "A1.1"), ("The loan rate was 5.1%.", "A3.1")):
        assert outcome(judge_one(memo, library, cell)) == ("cant_prove", "wrong_measure")
    table = "USD in millions,2024\nWeighted-average discount rate %,5.1\n"
    library = make_library(tmp_path, loans=table)
    assert outcome(judge_one("The discount rate was 5.1% in 2024.", library, "A1.1")) == PROVEN


def test_a_part_is_not_the_whole(tmp_path: Path) -> None:
    table = "USD in millions,Road,Rail,Total\nRevenue,136.2,78.4,214.6\n"
    library = make_library(tmp_path, segments=table)
    result = judge_one("Revenue was $136.2 million.", library, "A1.1")
    assert outcome(result) == ("cant_prove", "wrong_scope")
    assert outcome(judge_one("Road revenue was $136.2 million.", library, "A1.1")) == PROVEN
    assert outcome(judge_one("Revenue was $214.6 million.", library, "A1.3")) == PROVEN


# --- scope words that the memo leaves out ---------------------------------------

LEASES = """\
Warehouse leases,Square feet
Port Ellery warehouse and other locations,310
Mill Road warehouse (1),205
Several small depots,90
(1) Includes a yard next to the building
"""


@pytest.mark.parametrize(
    ("memo", "cell", "words"),
    [
        (
            "The single Port Ellery warehouse lease covers 310 square feet.",
            "A1.1",
            "and other locations",
        ),
        ("The largest lease, Port Ellery warehouse, has 310 feet.", "A1.1", "and other locations"),
        ("Mill Road warehouse alone has 205 feet.", "A2.1", "Includes a yard"),
        ("One depot has 90 feet.", "A3.1", "Several small depots"),
    ],
)
def test_one_is_not_several(tmp_path: Path, memo: str, cell: str, words: str) -> None:
    result = judge_one(memo, make_library(tmp_path, leases=LEASES), cell)
    assert outcome(result) == ("cant_prove", "wrong_scope")
    assert words in result.reason


def test_a_memo_that_says_what_the_source_says(tmp_path: Path) -> None:
    library = make_library(tmp_path, leases=LEASES)
    memo = "All in all, Port Ellery warehouse and others cover 310 feet."
    assert outcome(judge_one(memo, library, "A1.1")) == PROVEN
    # Without a word like "single", the reader is told.
    result = judge_one("The Port Ellery warehouse lease covers 310 feet.", library, "A1.1")
    assert outcome(result) == PROVEN
    assert 'leaves out "other"' in result.note
    result = judge_one("Mill Road warehouse covers 205 feet.", library, "A2.1")
    done = report.text(judge_all("Mill Road warehouse has 205 feet.", library, "A2.1"), "m", "")
    assert "Footnote:" in done
    assert "Includes a yard" in result.note


# --- 3. shares, changes and sums ----------------------------------------------

DUE = """\
"Lease payments due as of December 31, 2007 (USD in millions)",2008,2009,2010,Thereafter,Total
Office leases,10.0,9.0,8.0,42.0,69.0
Truck leases,20.0,15.0,10.0,5.0,50.0
"""


def test_a_share_of_a_row_is_defined(tmp_path: Path) -> None:
    library = make_library(tmp_path, due=DUE)
    share = {"calculation": "divide(A1.4, A1.5)"}
    memo = "Office leases run long. Of these payments, 61% are due after 2010."
    assert outcome(judge_one(memo, library, "A1.4", "A1.5", **share)) == PROVEN
    # A sentence that names a row of its own is not about the sentence before.
    memo = "Office leases run long. For truck leases, 61% is due after 2010."
    for number in ("A1.4", "A2.4"):
        cells = (number, "A1.5")
        steps = {"calculation": f"divide({number}, A1.5)"}
        result = judge_one(memo.replace("61%", "7%"), library, *cells, **steps)
        assert outcome(result)[0] == "cant_prove"


def test_a_share_of_something_else_is_not(tmp_path: Path) -> None:
    library = make_library(tmp_path, due=DUE)
    share = {"calculation": "divide(A2.5, A1.5)"}
    memo = "Truck leases were 72% of all rent."
    result = judge_one(memo, library, "A2.5", "A1.5", **share)
    assert outcome(result) == ("cant_prove", "wrong_measure")
    assert 'the memo names "Truck leases", the source figure is "Office leases"' in result.reason
    result = judge_one("Truck leases were $69.0 million.", library, "A1.5")
    assert outcome(result) == ("cant_prove", "wrong_measure")


# --- 4. signs, levels and differences -----------------------------------------

FLOWS = """\
USD in millions,2024,2023
Accretion of discount,(46.6),(40.1)
Other items,(12.8),(9.0)
Net income (loss),(30.0),(20.0)
Road revenue,136.2,130.9
Rail revenue,78.4,71.0
"""


@pytest.mark.parametrize(
    ("memo", "cells", "steps"),
    [
        ("Accretion of discount was $46.6 million in 2024.", ("A1.1",), ""),
        ("Other items, all losses, added $12.8 million in 2024.", ("A2.1",), ""),
        (
            "The net loss grew 50% in 2024.",
            ("A3.1", "A3.2"),
            "subtract(A3.1, A3.2), divide(#0, A3.2)",
        ),
        ("Road revenue rose to $136.2 million in 2024.", ("A4.1",), ""),
        (
            "The gap between Road and Rail revenue was $57.8 million in 2024.",
            ("A4.1", "A5.1"),
            "subtract(A4.1, A5.1)",
        ),
        (
            "Rail revenue was $57.8 million lower than Road revenue in 2024.",
            ("A5.1", "A4.1"),
            "subtract(A5.1, A4.1)",
        ),
    ],
)
def test_signs_that_fit(tmp_path: Path, memo: str, cells: tuple[str, ...], steps: str) -> None:
    given = {"calculation": steps} if steps else {}
    result = judge_one(memo, make_library(tmp_path, flows=FLOWS), *cells, **given)
    assert outcome(result) == PROVEN, result.reason


@pytest.mark.parametrize(
    ("memo", "cells", "steps", "code"),
    [
        ("Other items were a gain of $12.8 million in 2024.", ("A2.1",), "", "sign"),
        ("The net loss shrank, falling 50% in 2024.", ("A3.1", "A3.2"), "%", "sign"),
        ("Road revenue rose to $5.3 million in 2024.", ("A4.1", "A4.2"), "-", "definition"),
        ("Road and Rail revenue rose $57.8 million in 2024.", ("A4.1", "A5.1"), "-", "definition"),
        (
            "Road revenue was $57.8 million lower than Rail revenue in 2024.",
            ("A4.1", "A5.1"),
            "-",
            "sign",
        ),
    ],
)
def test_signs_that_do_not(
    tmp_path: Path, memo: str, cells: tuple[str, ...], steps: str, code: str
) -> None:
    calculation = f"subtract({', '.join(cells)})" if steps else cells[0]
    if steps == "%":
        calculation += f", divide(#0, {cells[1]})"
    library = make_library(tmp_path, flows=FLOWS)
    result = judge_one(memo, library, *cells, calculation=calculation)
    assert outcome(result) == ("cant_prove", code)


def test_a_difference_is_not_called_a_rise(tmp_path: Path) -> None:
    library = make_library(tmp_path, flows=FLOWS)
    given = {"calculation": "subtract(A4.1, A5.1)"}
    memo = "The gap between Road and Rail revenue was $99.0 million in 2024."
    assert "a rise of" not in judge_one(memo, library, "A4.1", "A5.1", **given).reason


# --- 5. a unit stated once for a list -------------------------------------------


def test_a_list_in_a_source_shares_its_unit(tmp_path: Path) -> None:
    page = "# Tax\n\nForeign tax was $278.5 and $119.4 million in 2024 and 2023.\n"
    library = make_library(tmp_path, page=page)
    given = {"evidence": [{"address": "A3.1", "quote": page.splitlines()[2]}]}
    given["calculation"] = "A3.1"
    memo = "Foreign tax was ${} in 2024."
    assert outcome(judge_one(memo.format("278.5 million"), library, **given)) == PROVEN
    result = judge_one(memo.format("278.5 billion"), library, **given)
    assert outcome(result) == ("cant_prove", "disagree")


# --- 6. amounts per something ---------------------------------------------------


def test_amounts_per_share_and_per_dollar(tmp_path: Path) -> None:
    table = ",2024\nBuyback cost,120.0\nShares bought,2.5\nFuel cost,30.0\n"
    library = make_library(tmp_path, page=table)
    per_share = {"calculation": "divide(A1.1, A2.1)"}
    memo = "The buyback cost $48.00 per share for the shares bought in 2024."
    assert outcome(judge_one(memo, library, "A1.1", "A2.1", **per_share)) == PROVEN
    memo = "The buyback cost $48,000 per share for the shares bought in 2024."
    result = judge_one(memo, library, "A1.1", "A2.1", **per_share)
    assert outcome(result) == ("cant_prove", "unit_unknown")
    memo = "Fuel cost 25 cents per dollar of buyback cost in 2024."
    given = {"calculation": "divide(A3.1, A1.1)"}
    assert outcome(judge_one(memo, library, "A3.1", "A1.1", **given)) == PROVEN
    memo = "Fuel cost 25 cents a day next to the buyback cost in 2024."
    result = judge_one(memo, library, "A3.1", "A1.1", **given)
    assert outcome(result) == ("cant_prove", "not_comparable")


# --- 7. and 8. periods --------------------------------------------------------

YEARS = "USD in millions,2016,2023,2024\nRevenue,733,3400,3592\n"


@pytest.mark.parametrize(
    ("memo", "cell"),
    [
        ("Revenue reached $3,592 million, up 4.9 times on the $733 million of 2016.", "A1.3"),
        ("Revenue was high in 2024, up from 2016. It came to $3,592 million.", "A1.3"),
        ("Revenue was $3,592 million, compared with $3,400 million in 2023.", "A1.3"),
    ],
)
def test_the_period_is_in_its_own_clause(tmp_path: Path, memo: str, cell: str) -> None:
    library = make_library(tmp_path, page=YEARS)
    first = read_memo(memo).checked[0]
    reply = {"figures": [entry(first.id, first.text, cell)]}
    results = judge(memo, library, answers_from([reply], memo)).results
    (result,) = [r for r in results if r.number.id == first.id]
    assert outcome(result) == PROVEN, result.reason


@pytest.mark.parametrize(
    "memo",
    [
        "Revenue was $3,400 million in 2024.",
        "In 2024, revenue was $3,400 million.",
        "# Results for 2024\n\nRevenue was $3,400 million.",
        "Revenue was $3,400 million and strong in 2024.",
        "In 2024, up from 2016, revenue was $3,400 million.",
    ],
)
def test_last_years_figure_still_fails(tmp_path: Path, memo: str) -> None:
    result = judge_one(memo, make_library(tmp_path, page=YEARS), "A1.2")
    assert outcome(result) == ("cant_prove", "wrong_period")


@pytest.mark.parametrize(
    "memo",
    [
        "In 2024 costs fell. Revenue was $3,400 million.",
        "Costs, high in 2024, were stable, and revenue was $3,400 million.",
    ],
)
def test_the_year_of_the_clause_before_counts(tmp_path: Path, memo: str) -> None:
    library = make_library(tmp_path, page=YEARS)
    assert outcome(judge_one(memo, library, "A1.2")) == ("cant_prove", "wrong_period")
    assert outcome(judge_one(memo.replace("3,400", "3,592"), library, "A1.3")) == PROVEN


def test_each_end_of_a_move_has_its_own_date(tmp_path: Path) -> None:
    table = "Loans at December 31 (USD in millions),2010,2012,2013\nLoans,90.0,85.0,71.0\n"
    library = make_library(tmp_path, page=table)
    memo = "Loans fell from $90.0 million at the start of 2011 to $71.0 million at the end of 2013."
    done = judge_all(memo, library, "A1.1", "A1.3")
    assert [outcome(result) for result in done.results] == [PROVEN, PROVEN]
    done = judge_all(memo.replace("71.0", "85.0"), library, "A1.1", "A1.2")
    assert outcome(done.results[0]) == ("cant_prove", "wrong_period")


def test_a_year_that_ends_in_january(tmp_path: Path) -> None:
    table = 'USD in millions,"January 31, 2008","January 31, 2010"\nLoans,90.0,85.0\n'
    library = make_library(tmp_path, page=table)
    memo = "Loans were ${} million at the end of 2007."
    assert outcome(judge_one(memo.format("90.0"), library, "A1.1")) == PROVEN
    result = judge_one(memo.format("85.0"), library, "A1.2")
    assert outcome(result) == ("cant_prove", "wrong_period")


def test_a_schedule_belongs_to_the_date_in_its_title(tmp_path: Path) -> None:
    library = make_library(tmp_path, due=DUE)
    memo = "At the end of 2007, office lease payments of $10.0 million were due within a year."
    assert outcome(judge_one(memo, library, "A1.1")) == PROVEN
    memo = "At the end of 2007, office lease payments due in 2009 were $10.0 million."
    assert outcome(judge_one(memo, library, "A1.1")) == ("cant_prove", "wrong_period")
    memo = "Office lease payments due after 2010 were $8.0 million."
    assert outcome(judge_one(memo, library, "A1.3")) == ("cant_prove", "wrong_period")


def test_a_quarter_of_something_is_no_period(tmp_path: Path) -> None:
    table = '"Twelve months ended June 30, 2024 (USD in millions)",2024\nFuel cost,30.0\n'
    library = make_library(tmp_path, page=table)
    memo = "Fuel cost was $30.0 million, about a quarter of the total."
    assert outcome(judge_one(memo, library, "A1.1")) == PROVEN
    for memo in (
        "Fuel cost was $30.0 million in the quarter.",
        "In the second quarter of 2024, fuel cost was $30.0 million.",
    ):
        result = judge_one(memo, library, "A1.1")
        assert outcome(result) == ("cant_prove", "wrong_period_length")


# --- tables with equal labels --------------------------------------------------


def test_equal_labels_are_not_equal_facts(tmp_path: Path) -> None:
    memo = "Revenue in the Road segment was $136.2 million in 2024."
    road, rail = "USD in millions,2024\nRevenue,136.2\n", "USD in millions,2024\nRevenue,78.4\n"
    result = judge_one(memo, make_library(tmp_path, page1=road, page2=rail), "A1.1")
    assert outcome(result) == PROVEN
    assert "page1 does not say what sets it apart from page2 > Revenue > 2024" in result.note
    named = make_library(tmp_path, page1=f"Road segment {road}", page2=f"Rail segment {rail}")
    result = judge_one(memo, named, "A1.1")
    assert (outcome(result), result.note) == (PROVEN, "")
    # If all they say is the same, one of them is wrong.
    same = make_library(tmp_path, page1=f"Road segment {road}", page2=f"Road segment {rail}")
    assert outcome(judge_one(memo, same, "A1.1")) == ("cant_prove", "sources_disagree")


# --- the order of the report ---------------------------------------------------


def test_what_looks_wrong_comes_before_what_is_only_unproven(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=YEARS)
    memo = "Rent was $7 million.\n\nRevenue was $3,400 million in 2024.\n\nCosts were $9 million."
    figures = [
        entry(1, "$7 million", verdict="unclear", reasoning="Not there."),
        entry(2, "$3,400 million", "A1.2", verdict="contradicted", reasoning="That is 2023."),
        entry(4, "$9 million", verdict="contradicted", reasoning="No costs."),
    ]
    done = judge(memo, library, answers_from([{"figures": figures}], memo))
    assert [(r.number.line, r.suspected) for r in done.results] == [
        (3, True),
        (5, True),
        (1, False),
    ]
    wanted = "2 look wrong ($3,400 million on line 3 and $9 million on line 5), 1 can't be proven."
    assert wanted in report.summary(done)
    text = report.text(done, "memo.md", "")
    first = text.index("LOOKS WRONG (2): the AI found a problem that code could not confirm")
    assert first < text.index("That is 2023.") < text.index("CAN'T PROVE (1)")
    data = report.as_json(done, None, "", "", 0)
    assert data["counts"]["cant_prove"] == 3
    assert data["counts"]["cant_prove_suspected"] == 2
    assert [found["status"] for found in data["results"]] == ["cant_prove"] * 3


# --- the last digit --------------------------------------------------------------


@pytest.mark.parametrize("verdict", ["supported", "contradicted"])
def test_the_last_digit(tmp_path: Path, verdict: str) -> None:
    table = "USD in thousands,2024\nRevenue,1000000\nFuel cost,632490\nStores,4\n"
    library = make_library(tmp_path, page=table)
    share = {"calculation": "divide(A2.1, A1.1)", "verdict": verdict}
    memo = "Fuel cost was {} of revenue in 2024."
    result = judge_one(memo.format("63.3%"), library, "A2.1", "A1.1", **share)
    assert outcome(result) == ("wrong", "last_digit")
    assert result.reason == "last digit: the source gives 63.2%."
    done = Check(read_memo(memo), library, (result,), ())
    assert "LAST DIGIT (1): wrong, but only in the last digit" in report.text(done, "m", "")
    assert report.exit_code(done) == 4
    # Two digits off, or a small number, is an ordinary mistake.
    result = judge_one(memo.format("63.4%"), library, "A2.1", "A1.1", **share)
    assert not result.minor
    result = judge_one("We had 5 stores in 2024.", library, "A3.1", verdict=verdict)
    assert not result.minor


def test_rounded_inputs_leave_the_last_digit_open(tmp_path: Path) -> None:
    table = "USD in millions,2024\nRevenue,1000\nFuel cost,632\n"
    library = make_library(tmp_path, page=table)
    share = {"calculation": "divide(A2.1, A1.1)"}
    result = judge_one("Fuel cost was 63.3% of revenue.", library, "A2.1", "A1.1", **share)
    assert outcome(result)[0] == "cant_prove"


# --- written calculations in the memo ---------------------------------------------

WORKED = """\
| Metric | Value | Period | How derived |
|---|---|---|---|
| Revenue growth | {growth} | 2024 | ({new} - 3,400) / 3,400 |
"""
GROWTH = {"calculation": "subtract(A1.3, A1.2), divide(#0, A1.2)"}


def judge_worked(library: Library, growth: str = "5.6%", new: str = "3,592") -> Check:
    memo = WORKED.format(growth=growth, new=new)
    evidence = [{"address": cell, "quote": ""} for cell in ("A1.3", "A1.2")]
    numbers = read_memo(memo).checked
    figures = [entry(numbers[0].id, growth, evidence=evidence, **GROWTH)]
    cells = ("A1.3", "A1.2", "A1.2")
    figures += [entry(n.id, n.text, c) for n, c in zip(numbers[1:], cells, strict=True)]
    return judge(memo, library, answers_from([{"figures": figures}], memo))


def test_figures_inside_a_calculation(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=YEARS)
    done = judge_worked(library)
    # Last year's figure belongs in there, although the period is 2024.
    assert [outcome(result) for result in done.results] == [PROVEN] * 4
    text = report.text(done, "memo.md", "")
    assert "PROVEN (4, 3 of them inside the calculation of another number)" in text
    assert text.count("\n1. ") == 1
    assert "\n2. " not in text
    assert "Its calculation uses 3,592, proven by page > Revenue > 2024 = 3592" in text


def test_a_wrong_figure_inside_a_calculation_is_not_hidden(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=YEARS)
    done = judge_worked(library, new="3,952")
    found = {result.number.text: outcome(result)[0] for result in done.results}
    assert found == {"5.6%": "proven", "3,952": "cant_prove", "3,400": "proven"}
    assert '"Revenue growth, How derived: 3,952"' in report.text(done, "memo.md", "")
    done = judge_worked(library, new="3,592,000")
    assert done.results[0].number.text == "3,592,000"
    assert done.results[0].status.value == "cant_prove"


# --- growth per year ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("memo", "steps", "expected"),
    [
        (
            "Revenue had a compound growth rate of 22.0% from 2016 to 2024.",
            "growth_rate(A1.1, A1.3, 8)",
            PROVEN,
        ),
        ("The eight-year CAGR of revenue was 22.0%.", "growth_rate(A1.1, A1.3, 8)", PROVEN),
        (
            "The five-year CAGR of revenue was 22.0%.",
            "growth_rate(A1.1, A1.3, 8)",
            ("cant_prove", "wrong_period_length"),
        ),
        # The model cannot choose the number of years to make a rate fit.
        (
            "Revenue had a CAGR of 48.8% from 2016 to 2024.",
            "growth_rate(A1.1, A1.3, 4)",
            ("cant_prove", "bad_calculation"),
        ),
        (
            "Revenue had a CAGR of 390.0% from 2016 to 2024.",
            "subtract(A1.3, A1.1), divide(#0, A1.1)",
            ("cant_prove", "definition"),
        ),
        (
            "Revenue rose 22.0% from 2016 to 2024.",
            "growth_rate(A1.1, A1.3, 8)",
            ("cant_prove", "definition"),
        ),
        (
            "Revenue shrank at a CAGR of 22.0% from 2016 to 2024.",
            "growth_rate(A1.3, A1.1, 8)",
            ("cant_prove", "bad_calculation"),
        ),
    ],
)
def test_growth_per_year(
    tmp_path: Path, memo: str, steps: str, expected: tuple[str, str | None]
) -> None:
    library = make_library(tmp_path, page=YEARS)
    result = judge_one(memo, library, "A1.1", "A1.3", calculation=steps)
    assert outcome(result) == expected, result.reason


# --- background evidence -------------------------------------------------------------


def test_a_heading_or_year_may_be_background(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=YEARS)
    memo = "Revenue was $3,592 million in 2024."
    for extra in ("A0.3", "A1.1"):
        given = {"calculation": "A1.3"}
        assert outcome(judge_one(memo, library, "A1.3", extra, **given)) == PROVEN
    result = judge_one(memo, library, "A1.3", "Z1.1", calculation="A1.3")
    assert outcome(result) == ("cant_prove", "bad_evidence")


# --- more units and names -------------------------------------------------------------


def test_a_price_in_a_table_without_a_unit(tmp_path: Path) -> None:
    prices = "Closing share price,2023,2024\nHigh,96.50,101.25\n"
    money = "USD in millions,2024\nCash,88.0\n"
    library = make_library(tmp_path, a=prices, b=money)
    result = judge_one("The share price closed at $101.25 in 2024.", library, "A1.2")
    assert (outcome(result), result.assumes_unit) == (PROVEN, "")
    result = judge_one("The share price closed at $101.25 million in 2024.", library, "A1.2")
    assert result.assumes_unit == "USD millions"  # shown, never silent


def test_equal_digits_without_any_unit(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=BARE)
    result = judge_one("Net income came to 614 in 2024.", library, "A2.1")
    assert outcome(result) == PROVEN
    assert result.note == "neither the memo nor the source states a unit."


def test_a_share_across_tables(tmp_path: Path) -> None:
    library = make_library(tmp_path, a=",2024\nFuel cost,30.0\n", b=",2024\nTotal cost,120.0\n")
    share = {"calculation": "divide(A1.1, B1.1)"}
    memo = "Fuel cost was {} of total cost in 2024."
    assert outcome(judge_one(memo.format("25%"), library, "A1.1", "B1.1", **share)) == PROVEN
    # A wrong result may come from different units, so it is not called wrong.
    given = {**share, "verdict": "contradicted"}
    result = judge_one(memo.format("31%"), library, "A1.1", "B1.1", **given)
    assert outcome(result) == ("cant_prove", "unit_unknown")


def test_amount_times_price(tmp_path: Path) -> None:
    table = "USD in millions,2024\nBarrels sold,2.0\nAverage price,60.5\nOther cost,3.0\n"
    library = make_library(tmp_path, page=table)
    memo = "Barrels sold at the average price brought in $121 million in 2024."
    steps = {"calculation": "multiply(A1.1, A2.1)"}
    assert outcome(judge_one(memo, library, "A1.1", "A2.1", **steps)) == PROVEN
    steps = {"calculation": "multiply(A1.1, A3.1)"}
    memo = "Barrels sold and other cost came to $6 million in 2024."
    result = judge_one(memo, library, "A1.1", "A3.1", **steps)
    assert outcome(result) == ("cant_prove", "not_comparable")


def test_weighted_averages_and_gross_titles(tmp_path: Path) -> None:
    table = (
        "Gross leased assets (USD in millions),2024\nTrucks,41.0\n"
        "Weighted average coupon %,4.2\nAdjusted EBITDA,50.0\nNet income,25.0\n"
        "Adjusted net income,27.0\n"
    )
    library = make_library(tmp_path, page=table)
    for memo, cell in (
        ("Trucks were $41.0 million in 2024.", "A1.1"),
        ("The coupon was 4.2% in 2024.", "A2.1"),
        ("Net income was $25.0 million, half of adjusted EBITDA, in 2024.", "A4.1"),
    ):
        assert outcome(judge_one(memo, library, cell)) == PROVEN, memo
    for memo, cell in (
        ("Adjusted net income was $25.0 million in 2024.", "A4.1"),
        ("Net income was $27.0 million in 2024.", "A5.1"),
    ):
        assert outcome(judge_one(memo, library, cell)) == ("cant_prove", "wrong_measure"), memo


def test_a_balance_is_named_by_its_title(tmp_path: Path) -> None:
    table = (
        '"Restructuring reserve (USD in millions)",Amount\n"Liability at December 31, 2006",8.4\n'
    )
    library = make_library(tmp_path, page=table)
    memo = "The restructuring reserve was $8.4 million at the end of 2006."
    assert outcome(judge_one(memo, library, "A1.1")) == PROVEN
    memo = "The pension fund was $8.4 million at the end of 2006."
    assert outcome(judge_one(memo, library, "A1.1")) == ("cant_prove", "wrong_measure")


def test_only_inside_a_name_is_not_a_limit(tmp_path: Path) -> None:
    table = "USD in millions,2024\nInterest-only loans,12.0\nLoans,40.0\n"
    library = make_library(tmp_path, page=table)
    memo = "All interest-only loans came to $12.0 million in 2024."
    assert outcome(judge_one(memo, library, "A1.1")) == PROVEN


def test_a_sum_of_a_whole_column(tmp_path: Path) -> None:
    table = "Square feet in millions,Area\nPort Ellery,1.10\nMill Road,1.28\nEast Quay,0.80\n"
    library = make_library(tmp_path, page=table)
    cells = ("A1.1", "A2.1", "A3.1")
    steps = {"calculation": "add(A1.1, A2.1), add(#0, A3.1)"}
    memo = "The three warehouses cover about 3.18 million feet."
    assert outcome(judge_one(memo, library, *cells, **steps)) == PROVEN
    steps = {"calculation": "add(A1.1, A2.1)"}
    memo = "The three warehouses cover about 2.38 million feet."
    result = judge_one(memo, library, *cells[:2], **steps)
    assert outcome(result) == ("cant_prove", "definition")


def test_a_named_row_that_the_calculation_leaves_out(tmp_path: Path) -> None:
    table = "USD in millions,2024\nFuel cost,30.0\nRevenue,300.0\nLand,120.0\n"
    library = make_library(tmp_path, page=table)
    steps = {"calculation": "divide(A1.1, A3.1)"}
    result = judge_one("Fuel cost was 25% of revenue in 2024.", library, "A1.1", "A3.1", **steps)
    assert outcome(result) == ("cant_prove", "definition")


def test_a_swing_has_only_a_size(tmp_path: Path) -> None:
    library = make_library(tmp_path, flows=FLOWS)
    steps = {"calculation": "subtract(A3.1, A3.2)"}
    memo = "Net income saw a swing of $10.0 million in 2024."
    assert outcome(judge_one(memo, library, "A3.1", "A3.2", **steps)) == PROVEN
    memo = "Net income rose $10.0 million in 2024."
    assert outcome(judge_one(memo, library, "A3.1", "A3.2", **steps))[0] == "cant_prove"


# --- lengths of time ----------------------------------------------------------

LENGTHS = (
    "Debt profile,2024,2023\nAverage maturity (years),10.8,9.4\nDays sales outstanding,45,51\n"
    "Lease term,6.2 years,5.9 years\nLoan life,7.5,7.1\n"
)


@pytest.mark.parametrize(
    ("memo", "cell", "expected"),
    [
        ("Average maturity lengthened to 10.8 years in 2024.", "A1.1", PROVEN),
        ("Average maturity lengthened to 9.4 years in 2024.", "A1.1", ("cant_prove", "disagree")),
        ("Average maturity was 9.4 years in 2024.", "A1.2", ("cant_prove", "wrong_period")),
        ("Average maturity was 10.8 months in 2024.", "A1.1", ("cant_prove", "disagree")),
        ("Average maturity was 129.6 months in 2024.", "A1.1", PROVEN),
        ("Average maturity was 10.8 days in 2024.", "A1.1", ("cant_prove", "not_comparable")),
        ("Average maturity was $10.8 million in 2024.", "A1.1", ("cant_prove", "not_comparable")),
        ("Days sales outstanding were 45 days in 2024.", "A2.1", PROVEN),
        ("Days sales outstanding were 45 weeks in 2024.", "A2.1", ("cant_prove", "disagree")),
        ("The lease term is 6.2 years in 2024.", "A3.1", PROVEN),
        ("The loan life is 7.5 years in 2024.", "A4.1", ("cant_prove", "unit_unknown")),
    ],
)
def test_lengths_of_time(
    tmp_path: Path, memo: str, cell: str, expected: tuple[str, str | None]
) -> None:
    library = make_library(tmp_path, page=LENGTHS)
    assert outcome(judge_one(memo, library, cell)) == expected


def test_a_wrong_length_of_time_is_called_wrong(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=LENGTHS)
    memo = "Average maturity lengthened to 9.4 years in 2024."
    result = judge_one(memo, library, "A1.1", verdict="contradicted")
    assert outcome(result) == ("wrong", "wrong_period")
    assert result.source_value == "10.8 years"


# --- the last round of small rules --------------------------------------------


def test_a_proven_number_next_to_a_flagged_one_says_so(tmp_path: Path) -> None:
    library = make_library(tmp_path, page="USD in millions,2024,2023\nRevenue,1250,2105\n")
    memo = (
        "Revenue fell from $2,055 million in 2023 to $1,250 million in 2024. It was $1,250 million."
    )
    numbers = read_memo(memo).checked
    figures = [
        entry(numbers[0].id, numbers[0].text, "A1.2", verdict="contradicted"),
        entry(numbers[1].id, numbers[1].text, "A1.1"),
        entry(numbers[2].id, numbers[2].text, "A1.1"),
    ]
    done = judge(memo, library, answers_from([{"figures": figures}], memo))
    found = {result.number.id: result for result in done.results}
    assert [found[n.id].status.value for n in numbers] == ["wrong", "proven", "proven"]
    note = "another number in this sentence is flagged."
    assert [note in found[n.id].note for n in numbers] == [False, True, False]
    assert note in report.text(done, "memo.md", "")


@pytest.mark.parametrize(
    ("title", "memo", "expected"),
    [
        ("Net income and average shares (USD in millions)", "Net income was $614 million", PROVEN),
        ("Average balances (USD in millions)", "Net income was $614 million", "wrong_measure"),
        ("Average net income (USD in millions)", "Net income was $614 million", "wrong_measure"),
        ("Averages (USD in millions)", "Net income was $614 million", "wrong_measure"),
        ("Gross amounts (USD in millions)", "Net income was $614 million", PROVEN),
    ],
)
def test_average_in_a_title(tmp_path: Path, title: str, memo: str, expected: Any) -> None:
    library = make_library(tmp_path, page=f"{title},2024\nNet income,614\n")
    result = judge_one(f"{memo} in 2024.", library, "A1.1")
    assert outcome(result) == (expected if expected == PROVEN else ("cant_prove", expected))
    assert ("the title of the table" in result.note) == ("average shares" in title)


FLOW = "USD in millions,2024,2023\nOperating cash flow,310.0,290.0\nRevenue,1550.0,1500.0\n"
SPENT = ",2024,2023\nCapital spending,101.0,95.0\n"


def test_a_calculation_with_one_table_that_states_no_unit(tmp_path: Path) -> None:
    library = make_library(tmp_path, flows=FLOW, spent=SPENT)
    cells = ("A1.1", "B1.1")
    steps = {"calculation": "subtract(A1.1, B1.1)"}
    for memo in (
        "Free cash flow was $209.0 million in 2024.",
        "Free cash flow rose to $209.0 million in 2024.",
    ):
        result = judge_one(memo, library, *cells, **steps)
        assert outcome(result) == PROVEN
        assert result.assumes_unit == "USD millions"
    for memo in (
        "Free cash flow was $219.0 million in 2024.",
        "Free cash flow was $209.0 billion in 2024.",
        "Free cash flow was $209.0 thousand in 2024.",
        "Free cash flow was -$209.0 million in 2024.",
    ):
        assert outcome(judge_one(memo, library, *cells, **steps))[0] == "cant_prove"
    share = {"calculation": "divide(B1.1, A2.1)"}
    result = judge_one(
        "Capital spending was 6.5% of revenue in 2024.", library, "B1.1", "A2.1", **share
    )
    assert outcome(result) == PROVEN
    result = judge_one(
        "Capital spending was 65% of revenue in 2024.", library, "B1.1", "A2.1", **share
    )
    assert outcome(result) == ("cant_prove", "unit_unknown")
    # Last year's spending does not belong in there.
    steps = {"calculation": "subtract(A1.1, B1.2)"}
    memo = "Free cash flow rose to $215.0 million in 2024."
    assert outcome(judge_one(memo, library, "A1.1", "B1.2", **steps))[0] == "cant_prove"


SPENDING = (
    "Purchases of equipment,(101.0),(95.0)\nInvesting cash flow,(140.0),(99.0)\n"
    "Capital spending,101.0,95.0\n"
)


@pytest.mark.parametrize(
    ("amount", "calculation", "status"),
    [
        ("209.0", "add(A1.1, A3.1)", "proven"),
        ("209.0", "subtract(A1.1, A5.1)", "proven"),
        ("170.0", "add(A1.1, A4.1)", "cant_prove"),  # all investing, not capital spending
        ("215.0", "add(A1.1, A3.2)", "cant_prove"),  # spending of the year before
        ("411.0", "add(A1.1, A5.1)", "cant_prove"),  # spending added
        ("411.0", "subtract(A1.1, A3.1)", "cant_prove"),
    ],
)
def test_free_cash_flow(tmp_path: Path, amount: str, calculation: str, status: str) -> None:
    library = make_library(tmp_path, flows=FLOW + SPENDING)
    cells = calculation[calculation.index("(") + 1 : -1].split(", ")
    memo = f"Free cash flow was ${amount} million in 2024."
    result = judge_one(memo, library, *cells, calculation=calculation)
    assert outcome(result)[0] == status


def test_one_figure_in_another_unit_stops_the_assumption_for_a_calculation(tmp_path: Path) -> None:
    library = make_library(tmp_path, flows=FLOW, spent=SPENT)
    memo = "Free cash flow was $209.0 million in 2024. Capital spending was $101.0 billion in 2024."
    numbers = read_memo(memo).checked
    figures = [
        entry(numbers[0].id, numbers[0].text, "A1.1", "B1.1", calculation="subtract(A1.1, B1.1)"),
        entry(numbers[1].id, numbers[1].text, "B1.1"),
    ]
    done = judge(memo, library, answers_from([{"figures": figures}], memo))
    assert {outcome(result) for result in done.results} == {("cant_prove", "unit_unknown")}


def test_a_rise_is_still_not_a_level(tmp_path: Path) -> None:
    library = make_library(tmp_path, flows=FLOW)
    steps = {"calculation": "subtract(A1.1, A1.2)"}
    memo = "Operating cash flow rose to $20.0 million in 2024."
    result = judge_one(memo, library, "A1.1", "A1.2", **steps)
    assert outcome(result) == ("cant_prove", "definition")


@pytest.mark.parametrize("unit", ["USD in millions", ""])
def test_earnings_per_share_from_two_tables(tmp_path: Path, unit: str) -> None:
    income = f"{unit},2024\nNet income,614.0\n"
    shares = "Average shares outstanding,2024\nDiluted,254.8\nBasic,250.0\n"
    library = make_library(tmp_path, income=income, shares=shares)
    steps = {"calculation": "divide(A1.1, B1.1)"}
    memo = "Net income per diluted share was ${} in 2024."
    cells = ("A1.1", "B1.1")
    right = judge_one(memo.format("2.41"), library, *cells, **steps)
    assert outcome(right) == PROVEN
    assert right.assumes_unit or "assumes that both" in right.note
    for wrong in ("2.46", "2,410", "2.41 million"):
        assert outcome(judge_one(memo.format(wrong), library, *cells, **steps))[0] == "cant_prove"


@pytest.mark.parametrize(
    ("memo", "status"),
    [
        ("Rent was $161.1 million in 2024.", "proven"),
        ("Rent was $161.1 billion in 2024.", "cant_prove"),
        ("Rent was $148.7 million in 2024.", "cant_prove"),
    ],
)
def test_a_list_with_spaces_before_its_commas(tmp_path: Path, memo: str, status: str) -> None:
    line = "Rent was $161.1 , $148.7 and $173.0 million in 2024, 2023 and 2022."
    library = make_library(tmp_path, notes=f"# Leases\n{line}\n")
    evidence = [{"address": "A2.1", "quote": line}]
    result = judge_one(memo, library, "A2.1", evidence=evidence)
    assert outcome(result)[0] == status
