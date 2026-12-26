"""The rules of comparison, with hand-made lookups in the sample table."""

from pathlib import Path

import pytest

from veriquant.calculate import CalculationError, calculate
from veriquant.compare import calculation_text, compare, source_value
from veriquant.library import Library, sources_from
from veriquant.memo import MemoNumber, read_memo

INCOME = """\
USD in millions,2022,2023,2024
Revenue,388.4,412.6,431.0
Cost of sales,(240.1),(251.7),(258.6)
Gross profit,148.3,160.9,172.4
Operating income,41.9,47.4,52.6
Net income,29.5,33.8,37.1
Net loss from discontinued operations,(5.0),(20.0),(12.0)
Other result,(5.0),(20.0),(12.0)
Employees,900,"1,180","1,250"
Diluted earnings per share,1.90,2.05,2.15
Tax rate %,21.0,20.0,22.5
Current ratio,2.1,2.3,2.5
Shares outstanding,17.0,17.1,17.3
Dividends (EUR),1.0,1.1,1.2
"""
NOTES = """\
Net sales fell 5% in the quarter. Margin fell to 40.0%. Costs rose $18 million.
Cash used in investing was $94 million. We paid about $5 million, or GBP 4 million.
"""
UNSTATED = "Item,2023,2024\nRevenue,412.6,431.0\nCosts,300.0,310.0\nGross margin,38.0,40.0\n"

R, C, G, OP, N, L, X, E, P, T, Q, S, D = (f"A{row}" for row in range(1, 14))

MARGIN_CHANGE = f"divide({G}.3, {R}.3), divide({G}.2, {R}.2), subtract(#0, #1)"


@pytest.fixture(scope="module")
def library(tmp_path_factory: pytest.TempPathFactory) -> Library:
    folder: Path = tmp_path_factory.mktemp("sources")
    files = {
        "income.csv": INCOME,
        "notes.txt": NOTES,
        "plain.csv": UNSTATED,
        "rates.csv": "Item,2024\nGross margin,0.40\n",
    }
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return sources_from([str(folder / name) for name in files])


def number(text: str) -> MemoNumber:
    return read_memo(text).checked[0]


def change(row: str, new: int = 3, old: int = 2) -> str:
    return f"subtract({row}.{new}, {row}.{old}), divide(#0, {row}.{old})"


def judge(text: str, calculation: str, library: Library) -> tuple[bool | None, str | None]:
    outcome = compare(number(text), calculate(calculation, library))
    assert outcome.agrees is True or outcome.code
    return outcome.agrees, outcome.code


@pytest.mark.parametrize(
    ("text", "calculation"),
    [
        ("Revenue was $431.0 million.", f"{R}.3"),
        ("Revenue was $431 million.", f"{R}.3"),
        ("Revenue was $0.43 billion.", f"{R}.3"),
        ("Revenue was USD 431,000 thousand.", f"{R}.3"),
        ("Revenue rose 4.5%.", change(R)),
        ("Revenue rose 4.5%.", f"divide({R}.3, {R}.2), subtract(#0, 1)"),
        ("Revenue rose 4.5%.", f"{change(R)}, multiply(#1, 100)"),
        ("Revenue rose $18.4 million.", f"subtract({R}.3, {R}.2)"),
        ("Gross margin was 40.0%.", f"divide({G}.3, {R}.3)"),
        ("Gross margin rose 1.0 percentage points.", MARGIN_CHANGE),
        ("Gross margin rose 100 basis points.", MARGIN_CHANGE),
        ("Cost of sales was $258.6 million.", f"{C}.3"),
        ("Cost of sales was $(258.6) million.", f"{C}.3"),
        ("Cost of sales rose $6.9 million.", f"subtract({C}.3, {C}.2)"),
        ("Cost of sales rose 2.7%.", change(C)),
        ("Cost of sales was 60.0% of revenue.", f"divide({C}.3, {R}.3)"),
        ("Net loss narrowed 40%.", change(L)),
        ("We had 1,250 employees.", f"{E}.3"),
        ("EPS was $2.15.", f"{P}.3"),
        ("EPS was $2.15 per diluted share.", f"{P}.3"),
        ("The tax rate was 22.5%.", f"{T}.3"),
        ("The tax rate rose 2.5 points.", f"subtract({T}.3, {T}.2)"),
        ("The current ratio was 2.5x.", f"{Q}.3"),
        ("The current ratio was 2.5.", f"{Q}.3"),
        ("Revenue averaged $410.7 million.", f"add({R}.1, {R}.2), add(#0, {R}.3), divide(#1, 3)"),
        ("Revenue per employee was $0.34 million.", f"divide({R}.3, {E}.3)"),
        ("Revenue was about $430 million.", f"{R}.3"),
        ("Revenue was more than $400 million.", f"{R}.3"),
        ("Revenue was at least $431.0 million.", f"{R}.3"),
        ("Revenue was under $450 million.", f"{R}.3"),
        ("Operating income improved 11.0%.", change(OP)),
        ("Sales fell 5%.", "B1.1"),
        ("Margin was 40.0%.", "B1.2"),
        ("Gross margin was 40.0%.", "C3.2"),
        ("Cash used was $94 million.", "B2.1"),
        ("Revenue rose 4.5%.", change("C1", 2, 1)),  # no unit needed for a ratio
    ],
)
def test_agrees(text: str, calculation: str, library: Library) -> None:
    assert judge(text, calculation, library) == (True, None)


@pytest.mark.parametrize(
    ("text", "calculation", "code"),
    [
        ("Revenue was $412.6 million.", f"{R}.3", "mismatch"),
        ("Revenue was $431.4 million.", f"{R}.3", "mismatch"),
        ("Revenue was $431.0 billion.", f"{R}.3", "wrong_unit"),
        ("Net income fell 9.8%.", change(N), "wrong_direction"),
        ("Cost of sales fell 2.7%.", change(C), "wrong_direction"),
        ("Net loss widened 40%.", change(L), "wrong_direction"),
        ("Sales rose 5%.", "B1.1", "wrong_direction"),
        ("Operating income worsened 11.0%.", change(OP), "wrong_direction"),
        ("Net income fell 12%.", change(N), "mismatch"),
        ("The tax rate rose 2.5%.", f"subtract({T}.3, {T}.2)", "wrong_unit"),
        ("Gross margin rose 1.0%.", MARGIN_CHANGE, "wrong_unit"),
        ("Revenue was about $500 million.", f"{R}.3", "mismatch"),
        ("Revenue was more than $450 million.", f"{R}.3", "mismatch"),
        ("Revenue was under $400 million.", f"{R}.3", "mismatch"),
        ("Revenue was $500.0 million.", "C1.2", "mismatch"),
    ],
)
def test_does_not_agree(text: str, calculation: str, code: str, library: Library) -> None:
    assert judge(text, calculation, library) == (False, code)


@pytest.mark.parametrize(
    ("text", "calculation", "code"),
    [
        ("Revenue grew 4.4%.", change(R), "rounding"),
        ("Revenue was $431.02 million.", f"{R}.3", "rounding"),
        ("Revenue was $400 million.", f"{R}.2", "rounding"),
        ("Revenue was over $431.0 million.", f"{R}.3", "rounding"),
        ("Revenue was about $450 million.", f"{R}.3", "approximate"),
        ("Operating income was about 13% of revenue.", f"divide({OP}.3, {R}.3)", "approximate"),
        ("Revenue was nearly $430 million.", f"{R}.3", "approximate"),
        ("Revenue was over $300 million.", f"{R}.3", "approximate"),
        ("Revenue was not more than $500 million.", f"{R}.3", "approximate"),
        ("Revenue was $431.0 million.", "C1.2", "unit_unknown"),
        ("Revenue was $431.0.", f"{R}.3", "unit_unknown"),
        ("Revenue was $431,000.", f"{R}.3", "unit_unknown"),
        ("Gross margin was 0.4%.", "D1.1", "unit_unknown"),  # or is 0.40 a fraction?
        ("Revenue was EUR 431.0 million.", f"{R}.3", "currency"),
        ("Revenue was 431.0%.", f"{R}.3", "not_comparable"),
        ("The tax rate was $22.5 million.", f"{T}.3", "not_comparable"),
        ("Staff cost $1,250.", f"{E}.3", "not_comparable"),
        ("The rate was 2.5 percentage points.", f"{T}.3", "not_comparable"),
        ("Other result was $12.0 million.", f"{X}.3", "sign"),
        ("Other result rose $8.0 million.", f"subtract({X}.2, {X}.3)", "sign"),
        ("Revenue changed 4.5%.", change(R), "sign"),
        ("The change in net income was 9.0%.", change(N, 2, 3), "sign"),
        ("Cost of sales improved 2.7%.", change(C), "definition"),
        ("Costs fell $18 million.", "B1.3", "sign"),
        ("Revenue was $430-$435 million.", f"{R}.3", "unreadable"),
    ],
)
def test_cannot_tell(text: str, calculation: str, code: str, library: Library) -> None:
    assert judge(text, calculation, library) == (None, code)


@pytest.mark.parametrize(
    ("calculation", "code"),
    [
        ("", "bad_calculation"),
        ("431.0", "bad_calculation"),
        ("A1.9", "bad_evidence"),
        ("A99.1", "bad_evidence"),
        ("add(A1.3, 18.4)", "bad_evidence"),
        ("add(A1.3, 5)", "bad_calculation"),
        ("divide(A1.3, 2)", "bad_calculation"),
        ("multiply(A1.3, 1000)", "bad_calculation"),
        ("subtract(A1.3, A1.2), divide(#1, A1.2)", "bad_calculation"),
        ("greater(A1.3, A1.2)", "bad_calculation"),
        ("exp(A1.3, A1.2)", "bad_calculation"),
        ("table_sum(Revenue, none), add(#0, A1.1)", "bad_evidence"),
        ("__import__('os'), add(A1.1, A1.2)", "bad_calculation"),
        ("A1.1 + A1.2", "bad_calculation"),
        (change(X), "definition"),
        ("add(A1.1, A8.1)", "not_comparable"),
        ("add(A1.1, A13.1)", "currency"),
        ("add(A1.1, C1.1)", "unit_unknown"),
        ("multiply(A1.1, A1.2)", "not_comparable"),
        (", ".join(["add(A1.1, A1.2)"] * 41), "bad_calculation"),
    ],
)
def test_calculations_that_are_refused(calculation: str, code: str, library: Library) -> None:
    with pytest.raises(CalculationError) as caught:
        calculate(calculation, library)
    assert caught.value.code == code


@pytest.mark.parametrize(
    ("text", "calculation", "value", "shown"),
    [
        ("$47.4 million", f"{OP}.3", "$52.6 million", None),
        ("fell 9.8%", change(N), "a rise of 9.8%", "(37.1 - 33.8) / 33.8 = 9.76%"),
        ("about 13%", f"divide({OP}.3, {R}.3)", "12.2%", "52.6 / 431.0 = 12.20%"),
        (
            "rose $5 million",
            f"subtract({R}.3, {R}.2)",
            "a rise of $18.4 million",
            "431.0 - 412.6 = 18.4",
        ),
        (
            "fell $5 million",
            f"subtract({N}.2, {N}.3)",
            "a fall of $3.3 million",
            "33.8 - 37.1 = -3.3",
        ),
        ("cost $5 million", f"{C}.3", "-$258.6 million", None),
        ("2x", f"divide({R}.3, {OP}.3)", "8.2x", "431.0 / 52.6 = 8.19"),
        ("1,000 people", f"{E}.3", "1,250", None),
        ("$2.10 per share", f"{P}.3", "$2.15", None),
        ("$5 million", "C1.2", "431.0 (unit not stated)", None),
        (
            "up 2%",
            f"subtract({T}.3, {T}.2)",
            "a rise of 2.5 percentage points",
            "22.5% - 20.0% = 2.50 points",
        ),
        (
            "averaged $400 million",
            f"add({R}.1, {R}.2), add(#0, {R}.3), divide(#1, 3)",
            "$410.7 million",
            "(388.4 + 412.6 + 431.0) / 3 = 410.7",
        ),
        ("$1 million", f"add({R}.1, {C}.1)", "$148.3 million", "388.4 + (-240.1) = 148.3"),
    ],
)
def test_what_the_report_shows(
    text: str, calculation: str, value: str, shown: str | None, library: Library
) -> None:
    found = calculate(calculation, library)
    assert source_value(number(text), found) == value
    assert calculation_text(number(text), found) == shown


def test_rounding_range_covers_the_corners(library: Library) -> None:
    found = calculate(change(R), library)
    assert 4.43 < found.low * 100 < 4.44
    assert 4.48 < found.high * 100 < 4.49


def test_percent_or_points_gives_both(library: Library) -> None:
    outcome = compare(number("Gross margin rose 1.0%."), calculate(MARGIN_CHANGE, library))
    assert outcome.reason == "the change is 1.0 percentage points, which is 2.6%."
