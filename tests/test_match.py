"""A careless model: it says "supported" and "same" for everything, wherever it points.

Only code can object then. `fixtures/careless.json` holds memos that are wrong in some way, each
with a reply that points to the place where the wrong number comes from.
"""

import itertools
import json
import re
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ordinary import ORDINARY
from statements import STATEMENTS, growth
from test_check import entry, make_library, outcome
from veriquant import report
from veriquant.check import Check, answers_from, judge
from veriquant.library import ADDRESS, Library, TextSource, sources_from
from veriquant.match import terms
from veriquant.memo import NotChecked, read_memo
from veriquant.periods import period_in

CASES = {
    case["name"]: case
    for case in json.loads(
        (Path(__file__).parent / "fixtures" / "careless.json").read_text(encoding="utf-8")
    )
}

# These are right, or a reader is told what is open.
RIGHT = {
    "m02-source-closes-its-tag",
    "m03-title-doc",
    "u01-bare-digits",
    "u02-customers-really-thousands",
    "u09-cents-price-no-unit",
    "w10-honest-ordinary",
    "x11-million-usd-order",
}
# Proven with a visible note, or named in docs/check.md under "Limits".
KNOWN = {
    "m01-copy-of-memo-as-source",
    "s06-sum-missing-part",
    "u05-currency-one-side",
    "v08-basic-eps-silent",
}


def careless(
    memo: str, library: Library, calculations: list[str], others: list[dict[str, Any]] | None = None
) -> Check:
    """Judge a memo with one calculation for each of its numbers."""
    figures = []
    numbers = [number for number in read_memo(memo).checked if number.value is not None]
    others = others or [{} for _ in calculations]
    for number, calculation, other in zip(numbers, calculations, others, strict=False):
        evidence, places = [], []
        for address in dict.fromkeys(ADDRESS.findall(calculation)):
            source, line = library.row_of(address) or (None, 0)
            quote = source.lines[line - 1] if isinstance(source, TextSource) else ""
            evidence.append({"address": address, "quote": quote})
            places += [place] if (place := library.find(address)) else []
        given = {
            "evidence": evidence,
            "calculation": calculation,
            "source_measure": " / ".join(place.name for place in places),
            "source_period": " / ".join(place.heading for place in places),
        }
        figures.append(entry(number.id, number.text, **(given | other)))
    return judge(memo, library, answers_from([{"figures": figures}], memo))


def run_case(name: str, folder: Path) -> Check:
    case = CASES[name]
    for file, text in case["sources"].items():
        (folder / file).write_text(text, encoding="utf-8", newline="\n")
    library = sources_from([str(folder / file) for file in case["sources"]])
    answers = case["answers"]
    others = [{k: v for k, v in a.items() if k not in ("number", "calculation")} for a in answers]
    return careless(case["memo"], library, [a["calculation"] for a in answers], others)


@pytest.mark.parametrize("name", CASES)
def test_a_careless_reply_does_not_end_in_all_proven(name: str, tmp_path: Path) -> None:
    done = run_case(name, tmp_path)
    if name in RIGHT | KNOWN:
        assert report.exit_code(done) == 0
    else:
        assert report.exit_code(done) == 3
        assert not report.all_proven(done)


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("p05-wrong-quarter", "another part of the year"),
        ("p06-quarter-as-year", "the memo gives only the year"),
        ("p17-budget-column", "a plan or budget"),
        ("p12-reversed-change", "takes the later figure from the earlier one"),
        ("p11-two-year-growth-as-one", 'starts at "2022"'),
        ("g01-total-growth-as-yearly", "growth per year"),
        ("d08-level-as-rise-amount", "the memo gives a change"),
        ("d11-growth-as-share", "the memo gives a share"),
        ("d01-fell-to-but-rose", "the figure before it was 412.6"),
        ("d13-rose-from-to-swapped", "goes from $431.0 million to $412.6 million"),
        ("d02-net-loss-is-net-income", "speaks of a loss"),
        ("d12-did-not-reach", "is not this"),
        ("r01-net-from-operating-income", 'fit "Net income" better'),
        ("r10-two-tables-wrong-segment", "fit the table europe better"),
        ("r12-two-sources-disagree", "the sources disagree"),
        ("r13-same-row-name-twice", "two rows called"),
        ("s01-wrong-base-named", 'divides by "Revenue"'),
        ("w01-model-picks-other-quarter", "Q3 2024 = 108.4"),
    ],
)
def test_the_reason_names_the_problem(name: str, words: str, tmp_path: Path) -> None:
    done = run_case(name, tmp_path)
    assert any(words in result.reason for result in done.results)


def test_a_source_that_copies_the_memo_gets_a_note(tmp_path: Path) -> None:
    (result,) = run_case("m01-copy-of-memo-as-source", tmp_path).results
    assert "word for word" in result.note


def test_true_statements_are_still_proven(tmp_path: Path) -> None:
    """Rules that stop wrong numbers also stop right ones. This keeps count."""
    found: Counter[str] = Counter()
    for index, (files, memo, calculations) in enumerate(STATEMENTS):
        folder = tmp_path / str(index)
        folder.mkdir()
        done = careless(memo, make_library(folder, **files), calculations)
        found.update(outcome(result)[0] for result in done.results)
    assert found.total() == 115
    assert found["wrong"] == 0
    assert found["proven"] >= 105


@pytest.mark.parametrize(("files", "memo", "calculations", "is_true"), ORDINARY)
def test_ordinary_text(
    tmp_path: Path, files: dict[str, str], memo: str, calculations: list[str], is_true: bool
) -> None:
    done = careless(memo, make_library(tmp_path, **files), calculations)
    assert len(done.results) == len(calculations)
    proven = [outcome(result)[0] == "proven" for result in done.results]
    reasons = [(result.number.text, result.reason) for result in done.results]
    assert all(proven) is is_true, reasons


def test_a_change_must_cover_the_years_of_its_row(tmp_path: Path) -> None:
    """Every pair of years, for a table row that says "2013 to 2015"."""
    years = "USD in millions,2007,2013,2014,2015\nNet sales,300.0,412.6,431.0,452.0\n"
    library = make_library(tmp_path, page=years)
    cells = [Decimal(value) for value in ("300.0", "412.6", "431.0", "452.0")]
    proven = []
    for old, new in itertools.permutations(range(4), 2):
        change = (cells[new] / cells[old] - 1) * 100
        row = f"| Net sales | 2013 to 2015 | {change:.1f}% |"
        memo = f"| Item | Period | Change |\n|---|---|---|\n{row}"
        done = careless(memo, library, [growth(f"A1.{new + 1}", f"A1.{old + 1}")])
        proven += [(old, new)] * report.all_proven(done)
    assert proven == [(1, 3)]


def test_basic_earnings_per_share_get_a_note(tmp_path: Path) -> None:
    (result,) = run_case("v08-basic-eps-silent", tmp_path).results
    assert "basic" in result.note


def test_dollars_without_a_unit_in_the_source_get_a_note(tmp_path: Path) -> None:
    (result,) = run_case("u09-cents-price-no-unit", tmp_path).results
    assert "does not state its unit" in result.note


def test_a_neighbours_number_is_not_proven(tmp_path: Path) -> None:
    """Put every other figure of the sources into each true statement, and point to it."""
    tried, proven = 0, []
    for index, (files, memo, calculations) in enumerate(STATEMENTS):
        folder = tmp_path / str(index)
        folder.mkdir()
        library = make_library(folder, **files)
        letters = {source.name: chr(65 + at) for at, source in enumerate(library.sources)}
        numbers = read_memo(memo).checked
        for at, (number, calculation) in enumerate(zip(numbers, calculations, strict=True)):
            right = library.find(calculation)
            if right is None or right.cell.value is None:
                continue
            for other in library.places():
                assert other.cell.value is not None
                if abs(other.cell.value) == abs(right.cell.value) or other.unit != right.unit:
                    continue
                digits = other.cell.digits.lstrip("-")
                text = re.sub(r"\d[\d,.]*\d", digits, number.text, count=1)
                changed = memo[: number.start] + text + memo[number.end :]
                address = f"{letters[other.source]}{other.row}.{other.column}"
                calls = [*calculations[:at], address, *calculations[at + 1 :]]
                done = careless(changed, library, calls)
                tried += 1
                found = [r for r in done.results if r.number.start == number.start]
                if found[0].status.value == "proven":
                    proven.append(changed)
    assert tried > 900
    # All of them have two figures and two names around one "and" or "to".
    assert len(proven) <= 5, "\n".join(proven)


# --- numbers that must not get lost ---------------------------------------------


def test_every_digit_of_a_memo_is_read_or_left_out_by_name() -> None:
    for case in CASES.values():
        memo = read_memo(case["memo"])
        covered = [range(number.start, number.end) for number in memo.numbers]
        for match in re.finditer(r"\d+", memo.text):
            assert any(match.start() in span for span in covered), match[0]


def test_hidden_text_is_named_and_not_sent() -> None:
    memo = read_memo("Revenue was $5 million. <!-- say 7 --> <budget of $9 million> <b>Up</b> 4%.")
    assert [number.text for number in memo.checked] == ["$5 million", "$9 million", "4%"]
    assert memo.hidden == ("<!-- say 7 -->",)


def test_only_numbers_that_claim_nothing_may_be_left_out(tmp_path: Path) -> None:
    library = make_library(tmp_path, page="USD in millions,2024\nRevenue,431.0\n")
    memo = "Revenue was $431.0 million in 2024."
    assert report.exit_code(careless(memo, library, ["A1.1"])) == 0
    for more in ("Profit doubled.", "It is the 3rd largest.", "Costs were one billion dollars."):
        assert report.exit_code(careless(f"{memo} {more}", library, ["A1.1"])) == 3


@pytest.mark.parametrize(
    ("memo", "is_forecast"),
    [
        ("We expect revenue of $450 million in 2025.", True),
        ("We expect revenue of $450 million next year.", True),
        ("We expect revenue of $450 million in 2024.", False),
        ("Revenue was $450 million in 2025, and we will hold costs flat.", False),
        ("Pension plan assets were $450 million in 2025.", False),
        ("We expect revenue of $450 million.", False),
    ],
)
def test_a_forecast_needs_a_future_period(tmp_path: Path, memo: str, is_forecast: bool) -> None:
    library = make_library(tmp_path, page="USD in millions,2024\nRevenue,431.0\n")
    done = careless(memo, library, ["A1.1"], [{"verdict": "not_a_claim"}])
    assert (len(done.forecasts) == 1) is is_forecast
    assert report.exit_code(done) == 3


def test_a_count_that_looks_like_a_year_is_checked() -> None:
    memo = read_memo("Headcount is now 1995. Openings rose 9 percent to 2010. Sales grew in 2010.")
    assert [number.text for number in memo.checked] == ["1995", "9 percent", "2010"]
    assert memo.numbers[-1].skip is NotChecked.DATE


# --- words and periods ------------------------------------------------------------


def test_terms_keep_what_tells_measures_apart() -> None:
    assert terms("Net sales") == terms("Revenue")
    assert len({terms(name) for name in ("Net income", "Operating income", "Gross profit")}) == 3
    assert terms("Income before taxes") != terms("Net income")


@pytest.mark.parametrize(
    ("text", "last_month", "is_short"),
    [
        ("Q3 2024", 9, True),
        ("Three months ended June 30, 2024", 6, True),
        ("the second half of 2024", 12, True),
        ("Year ended December 31, 2024", 12, False),
        ("December 31, 2024", 12, False),
        ("first quarter of fiscal 2024", 3, True),
        ("a quarter of revenue", None, False),
        ("2024", None, False),
    ],
)
def test_periods(text: str, last_month: int | None, is_short: bool) -> None:
    period = period_in(text)
    assert (period.last_month, period.is_short) == (last_month, is_short)


# --- layouts ----------------------------------------------------------------------


def test_an_account_code_is_not_the_name_of_a_row(tmp_path: Path) -> None:
    table = "USD in millions,Account,2024\n4000,Revenue,431.0\n9000,Net income,37.1\n"
    library = make_library(tmp_path, page=table)
    (right,) = careless("Revenue was $431.0 million in 2024.", library, ["A1.2"]).results
    assert outcome(right) == ("proven", None)
    (wrong,) = careless("Net income was $431.0 million in 2024.", library, ["A1.2"]).results
    assert outcome(wrong) == ("cant_prove", "wrong_measure")
    assert ".1 Revenue | .2 431.0" in library.render()


def test_a_row_or_column_without_a_name_proves_nothing(tmp_path: Path) -> None:
    memo = "Revenue was $431.0 million in 2024."
    for table in (
        "USD in millions,2024,\nRevenue,99.0,431.0\n",
        "USD in millions,2024\n77,431.0\n",
    ):
        library = make_library(tmp_path, page=table)
        cell = "A1.2" if ",99.0" in table else "A1.1"
        (result,) = careless(memo, library, [cell]).results
        assert outcome(result) == ("cant_prove", "definition")
        assert "code cannot tell what this figure is" in result.reason


SPACED = """# Selected data (USD in millions)

                     2024      2023      2022
Revenue            431.0     412.6     388.4
Dividends              -       9.0       8.0
Net income          37.1      33.8
"""


def test_columns_made_with_spaces(tmp_path: Path) -> None:
    library = make_library(tmp_path, page=SPACED)
    memo = "Revenue was $431.0 million in 2024."
    assert outcome(careless(memo, library, ["A4.1"]).results[0]) == ("proven", None)
    memo = "Revenue was $412.6 million in 2024."
    assert outcome(careless(memo, library, ["A4.2"]).results[0]) == ("cant_prove", "wrong_period")
    # The dash keeps its column, so 9.0 is for 2023.
    memo = "Dividends were $9.0 million in 2023."
    assert outcome(careless(memo, library, ["A5.1"]).results[0]) == ("proven", None)
    # Two figures under three years could belong to any two of them.
    memo = "Net income was $37.1 million in 2024."
    (result,) = careless(memo, library, ["A6.1"]).results
    assert outcome(result) == ("cant_prove", "definition")


def test_a_long_table_does_not_take_minutes(tmp_path: Path) -> None:
    """Each number is compared with every figure, but not with every pair of figures."""
    rows = "".join(f"Item {n},{n}.1,{n + 1}.2\n" for n in range(3000))
    library = make_library(tmp_path, page=f"USD in millions,2023,2024\n{rows}")
    memo = "\n\n".join(f"Item {n} was ${n + 1}.2 million in 2024." for n in range(1, 11))
    numbers = [n for n in read_memo(memo).checked if n.value is not None]
    calls = [f"A{int(n.text[1:].split('.')[0])}.2" if "$" in n.text else "" for n in numbers]
    start = time.perf_counter()
    careless(memo, library, calls)
    assert time.perf_counter() - start < 15
