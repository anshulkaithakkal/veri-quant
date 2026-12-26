import random
import re
from decimal import Decimal

import pytest

from veriquant.memo import Direction, Hedge, MemoNumber, NotChecked, read_memo
from veriquant.units import Kind

SAMPLE = """\
# Harbor Tools: 2024 results

Revenue rose 4.5% to $431.0 million in 2024. Gross margin was 40.0%.
Operating income was $47.4 million, while net income fell 9.8%.
Adjusted EBITDA was $68.0 million, and operating income was about 13% of revenue.
We expect revenue of about $450 million in 2025.
"""


def only(text: str) -> MemoNumber:
    (number,) = read_memo(text).checked
    return number


def skipped(text: str) -> list[tuple[str, NotChecked]]:
    return [(number.text, number.skip) for number in read_memo(text).numbers if number.skip]


def test_the_sample_memo() -> None:
    memo = read_memo(SAMPLE)
    assert [(n.line, n.text, n.claim) for n in memo.checked] == [
        (3, "4.5%", "Revenue rose 4.5%"),
        (3, "$431.0 million", "to $431.0 million in 2024"),
        (3, "40.0%", "Gross margin was 40.0%"),
        (4, "$47.4 million", "Operating income was $47.4 million"),
        (4, "9.8%", "net income fell 9.8%"),
        (5, "$68.0 million", "Adjusted EBITDA was $68.0 million"),
        (5, "13%", "operating income was about 13% of revenue"),
        (6, "$450 million", "We expect revenue of about $450 million in 2025"),
    ]
    assert [(n.line, n.text) for n in memo.numbers if n.skip is NotChecked.DATE] == [
        (1, "2024"),
        (3, "2024"),
        (6, "2025"),
    ]
    assert [n.text for n in memo.checked if n.may_be_forecast] == ["$450 million"]
    assert {n.heading for n in memo.checked} == {"Harbor Tools: 2024 results"}
    assert [n.id for n in memo.numbers] == list(range(1, 12))


# --- nothing is dropped -------------------------------------------------------

DIGIT = re.compile(r"[\d\u00b9\u00b2\u00b3\u2070\u2074-\u2079\u00bc-\u00be\u2150-\u215e]")
PIECES = [
    *("Revenue", "rose", "fell to", "from", "to", "and", "between", "doubled", "half", "a quarter"),
    *("$", "\u20ac", "US$", "USD", "(", ")", "-", "\u2013", "\u2014", "\u2212", "~", "<", ">", "+"),
    *("4.5", "431.0", "1,234", "1 234", "2024", "'24", "5", "0", "\u0664", "\u00bd", "\u00b9"),
    *("%", " percent", " million", "bn", "k", "x", " times", "bps", "dollars", "cents", "3-for-1"),
    *("Q3", "FY24", "December 31, 2024", "12 months", "[1]", "note 5", "S&P 500", "a-24.csv", ".5"),
    *(
        "\n",
        "\n\n",
        "\n1. ",
        "\n2) ",
        "# ",
        "## 2.1 ",
        "| ",
        " |",
        "\n|---|---|\n",
        "https://a.b/3",
    ),
    *(
        ". ",
        ", ",
        "; ",
        " ",
        " ",
        "/",
        ":",
        "*",
        "_",
        "`",
        "\\",
        "\\|",
        "&#36;",
        "<b>",
        "<!-- 5 -->",
    ),
]


def test_every_digit_belongs_to_exactly_one_number() -> None:
    chooser = random.Random(0)
    for _ in range(3000):
        text = "".join(
            chooser.choice(PIECES) + chooser.choice(["", " "])
            for _ in range(chooser.randint(1, 14))
        )
        memo = read_memo(text)
        assert len(memo.text) == len(text)
        owners = [0] * len(text)
        for number in memo.numbers:
            for position in range(number.start, number.end):
                owners[position] += 1
            if number.value is not None:  # never half of a longer number
                assert not re.match(r"[.,]?\d", memo.text[number.end :]), text
                assert not re.search(r"\d[.,]?\Z", memo.text[: number.start]), text
        for position, character in enumerate(memo.text):
            assert owners[position] == 1 or not DIGIT.match(character), text


def test_long_memos_are_read_quickly() -> None:
    text = "Revenue rose 4.5% to $431.0 million in 2024. " * 1000
    assert len(read_memo(text).checked) == 2000


@pytest.mark.parametrize("text", ["", "\n\n", "No figures here.", "|---|---|", "| a |\n|---|"])
def test_nothing_to_find(text: str) -> None:
    assert read_memo(text).numbers == ()


# --- values and units ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value", "decimals", "kind", "currency", "scale"),
    [
        ("$47.4 million", "47.4", 1, Kind.AMOUNT, "$", 10**6),
        ("**$47.4** million", "47.4", 1, Kind.AMOUNT, "$", 10**6),
        ("$47.4m", "47.4", 1, Kind.AMOUNT, "$", 10**6),
        ("$47.4-million", "47.4", 1, Kind.AMOUNT, "$", 10**6),
        ("USD 1,234.5 bn", "1234.5", 1, Kind.AMOUNT, "USD", 10**9),
        ("5 million euros", "5", 0, Kind.AMOUNT, "EUR", 10**6),
        ("\u00a35k", "5", 0, Kind.AMOUNT, "GBP", 10**3),
        ("1,250 employees", "1250", 0, Kind.AMOUNT, None, None),
        ("4.50%", "4.50", 2, Kind.PERCENT, None, 1),
        ("4.5 per cent", "4.5", 1, Kind.PERCENT, None, 1),
        ("5 percentage points", "5", 0, Kind.POINTS, None, 1),
        ("5% points", "5", 0, Kind.POINTS, None, 1),
        ("50 basis points", "0.50", 2, Kind.POINTS, None, 1),
        ("2.5x", "2.5", 1, Kind.RATIO, None, 1),
        ("$2.15 per diluted share", "2.15", 2, Kind.PER_SHARE, "$", 1),
        ("45 cents a share", "0.45", 2, Kind.PER_SHARE, "$", 1),
        ("$(94) million", "-94", 0, Kind.AMOUNT, "$", 10**6),
        ("-$94 million", "-94", 0, Kind.AMOUNT, "$", 10**6),
        ("\u221294%", "-94", 0, Kind.PERCENT, None, 1),
        (".5%", "0.5", 1, Kind.PERCENT, None, 1),
    ],
)
def test_amounts(
    text: str, value: str, decimals: int, kind: Kind, currency: str | None, scale: int | None
) -> None:
    number = only(f"The figure was {text}.")
    assert (number.value, number.decimals) == (Decimal(value), decimals)
    assert (number.unit.kind, number.unit.currency, number.unit.scale) == (kind, currency, scale)


@pytest.mark.parametrize(
    "text",
    [
        "$430-$450 million",
        "4\u20135%",
        "between $4 and $5 million",
        "$4 to $5 million",
        "431,0",
        "1.234,5",
        "1 234",
        "4\u00bd%",
        "5/8",
        "3:1",
        "1e5",
        "\u0664\u0665",
        "\u00b15%",
        "1.2.3",
    ],
)
def test_a_number_that_cannot_be_read_is_kept_with_a_reason(text: str) -> None:
    number = only(f"The figure was {text}.")
    assert number.value is None
    assert number.problem


def test_brackets_in_a_sentence_may_be_an_aside() -> None:
    assert only("Revenue rose sharply (4.5%).").sign_unclear
    inside = read_memo("Gross margin was 40.0% (39.0% in 2023).").checked[1]
    assert (inside.text, inside.sign_unclear) == ("39.0%", False)


def test_from_and_to_share_a_unit() -> None:
    first, second = read_memo("Revenue rose from $412.6 to $431.0 million.").checked
    assert first.unit == second.unit
    # Two amounts, not a range.
    assert len(read_memo("Revenue rose $5 million to $431.0 million.").checked) == 2


# --- words around a number ----------------------------------------------------


@pytest.mark.parametrize(
    ("words", "hedge"),
    [
        ("about", Hedge.ABOUT),
        ("roughly", Hedge.ABOUT),
        ("~", Hedge.ABOUT),
        ("nearly", Hedge.NEARLY),
        ("just under", Hedge.NEARLY),
        ("more than", Hedge.OVER),
        (">", Hedge.OVER),
        ("at least", Hedge.AT_LEAST),
        ("no less than", Hedge.AT_LEAST),
        ("less than", Hedge.UNDER),
        ("no more than", Hedge.AT_MOST),
        ("not more than", Hedge.UNCLEAR),
        ("exactly", None),
    ],
)
def test_hedges_before_a_number(words: str, hedge: Hedge | None) -> None:
    assert only(f"Costs were {words} $5 million.").hedge is hedge


def test_hedges_after_a_number() -> None:
    assert only("We have 400+ stores.").hedge is Hedge.AT_LEAST
    assert only("Costs were $5 million or less.").hedge is Hedge.AT_MOST


@pytest.mark.parametrize(
    ("text", "direction"),
    [
        ("Net income fell 9.8%", Direction.DOWN),
        ("Costs were up 5%", Direction.UP),
        ("Sales were up to $5 million", None),
        ("There was a 5% decline in costs", Direction.DOWN),
        ("Sales saw 5% organic growth", Direction.UP),
        ("Margin improved 1.0 points", Direction.BETTER),
        ("Costs did not fall 5%", Direction.UNCLEAR),
        ("While costs rose, margin was 5%", None),
        ("Tax was 13% of revenue growth", None),
        ("The cost-up project took 5%", None),
    ],
)
def test_direction(text: str, direction: Direction | None) -> None:
    assert only(f"{text}.").direction is direction


def test_a_level_is_not_a_change() -> None:
    assert only("Revenue rose to $5 million.").is_level
    assert only("Margin fell to about 5%.").is_level
    assert not only("Revenue rose $5 million.").is_level
    first, second = read_memo("Revenue rose by $5 million to $9 million.").checked
    assert (first.is_level, second.is_level) == (False, True)
    assert (first.direction, second.direction) == (Direction.UP, None)


def test_amounts_in_a_list_share_a_unit() -> None:
    def scales(text: str) -> list[int | None]:
        return [number.unit.scale for number in read_memo(text).checked]

    assert scales("Gains were $278.5 and $119.4 million.") == [10**6, 10**6]
    assert scales("Gains were $1.5, $2.5, and $3.5 billion.") == [10**9] * 3
    assert scales("We paid $431,000 and $5 million.") == [None, 10**6]
    assert scales("We hired 5 people and paid $5 million.") == [None, 10**6]
    assert scales("Fees were $5 for each of them, and $3 million in all.") == [None, 10**6]


def test_direction_does_not_cross_a_sentence() -> None:
    assert only("Costs rose. Margin was 5%.").direction is None


@pytest.mark.parametrize(
    ("text", "claims"),
    [
        (
            "We bought 2.5 million shares at an average price of $45.20 per share.",
            ["We bought 2.5 million shares", "at an average price of $45.20 per share"],
        ),
        (
            "Revenue was $5 million in 2024 and $4 million in 2023.",
            ["Revenue was $5 million in 2024", "$4 million in 2023"],
        ),
        ("In 2024, revenue was $5 million, a record.", ["In 2024, revenue was $5 million"]),
    ],
)
def test_claims_keep_the_words_about_the_number(text: str, claims: list[str]) -> None:
    assert [number.claim for number in read_memo(text).checked] == claims


# --- what is not checked ------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "found", "skip"),
    [
        ("on December 31, 2024", "December 31, 2024", NotChecked.DATE),
        ("on 31 December 2024", "31 December 2024", NotChecked.DATE),
        ("on 2024-12-31", "2024-12-31", NotChecked.DATE),
        ("on 12/31/24", "12/31/24", NotChecked.DATE),
        ("in Q3 2024", "Q3 2024", NotChecked.DATE),
        ("in 1Q24", "1Q24", NotChecked.DATE),
        ("in FY24", "FY24", NotChecked.DATE),
        ("in 2023/24", "2023/24", NotChecked.DATE),
        ("over 12 months", "12 months", NotChecked.PERIOD),
        ("over 1,200 days", "1,200 days", NotChecked.PERIOD),
        ("a 10-year note", "10-year", NotChecked.PERIOD),
        ("see note 5", "note 5", NotChecked.REFERENCE),
        ("see pages 12-14", "pages 12-14", NotChecked.REFERENCE),
        ("text[1]", "[1]", NotChecked.REFERENCE),
        ("revenue\u00b9", "\u00b9", NotChecked.REFERENCE),
        ("the S&P 500", "S&P 500", NotChecked.REFERENCE),
        ("Form 10-K", "Form 10-K", NotChecked.REFERENCE),
        ("Level 3 assets", "Level 3", NotChecked.REFERENCE),
        ("the 3rd largest", "3rd", NotChecked.RANK),
        ("https://a.com/5?x=6", "https://a.com/5?x=6", NotChecked.LINK),
        ("income-2024.csv", "income-2024.csv", NotChecked.LINK),
        ("nearly doubled", "doubled", NotChecked.IN_WORDS),
        ("a third of sales", "a third", NotChecked.IN_WORDS),
        ("a 3-fold rise", "3-fold", NotChecked.IN_WORDS),
        ("twelve million dollars", "twelve million", NotChecked.IN_WORDS),
        ("half of sales", "half", NotChecked.IN_WORDS),
    ],
)
def test_not_checked(text: str, found: str, skip: NotChecked) -> None:
    assert skipped(f"We refer to {text} here.") == [(found, skip)]


@pytest.mark.parametrize("text", ["the first half", "a half-year", "costs in a quarter"])
def test_periods_in_words_are_not_amounts(text: str) -> None:
    assert read_memo(f"This was {text}.").numbers == ()


def test_numbering() -> None:
    text = "## 2.1 Results\n\n1. Costs were $5 million.\n2) Sales were $6 million.\n"
    assert skipped(text) == [
        ("2.1", NotChecked.NUMBERING),
        ("1.", NotChecked.NUMBERING),
        ("2)", NotChecked.NUMBERING),
    ]


def test_a_wrapped_line_is_not_a_list_number() -> None:
    number = only("The number of stores we opened was\n412. Costs were flat.")
    assert (number.text, number.line) == ("412", 2)


@pytest.mark.parametrize(
    "text",
    ["Headcount was 2024.", "We had 2000 employees.", "Cost was $2024.", "Orders rose by 2024."],
)
def test_an_amount_that_looks_like_a_year_is_checked(text: str) -> None:
    assert only(text).value in (2024, 2000)


@pytest.mark.parametrize("text", ["Notes 5% due.", "Item 5 million.", "sections 4.5%"])
def test_an_amount_after_a_reference_word_is_checked(text: str) -> None:
    assert only(text).value is not None


# --- tables in a memo ---------------------------------------------------------


def test_a_table_in_the_memo() -> None:
    text = (
        "Intro.\n\n| USD in millions | 2024 | % change |\n|---|--:|---|\n"
        "| Revenue | 431.0 | 4.5 |\n| Net loss | (94) | n/a |\n"
    )
    revenue, change, loss = read_memo(text).checked
    assert (revenue.claim, revenue.line) == ("Revenue, 2024: 431.0", 5)
    assert (revenue.unit.currency, revenue.unit.scale) == ("USD", 10**6)
    assert change.unit.kind is Kind.PERCENT
    assert (loss.value, loss.sign_unclear) == (-94, False)
    assert skipped(text) == [("2024", NotChecked.DATE)]


@pytest.mark.parametrize(
    ("text", "value", "scale"),
    [
        ("Revenue was $5,692M.", "5692", 10**6),
        ("Revenue was $3.6B.", "3.6", 10**9),
        ("We sold 1,400K units.", "1400", 10**3),
        ("Revenue was +$5,212M.", "5212", 10**6),
        ("The result was ($5.2MM).", "5.2", 10**6),
        ("The result was -$5M.", "-5", 10**6),
    ],
)
def test_capital_letters_for_scales(text: str, value: str, scale: int) -> None:
    number = only(text)
    assert (str(number.value), number.unit.scale) == (value, scale)


def test_m_may_mean_thousand() -> None:
    million, unclear = read_memo("Revenue was $5.2MM and cost $6M.").checked
    assert million.unit.scale == 10**6
    assert unclear.value is None
    assert read_memo("3M sells tape.").checked == ()


@pytest.mark.parametrize(
    ("text", "checked", "constants"),
    [
        ("The share is 6,129 / 9,402.", ["6,129", "9,402"], []),
        (
            "Growth was (5,692 - 5,120) / 5,120 = 11.2%.",
            ["5,692", "5,120", "5,120", "11.2%"],
            [],
        ),
        ("It is (3.6/0.7)^(1/8) - 1.", ["3.6", "0.7"], ["1/8", "1"]),
        ("Take $5 million to the power 1/2, minus 1.", ["$5 million"], ["1/2", "1"]),
        ("The mean is (5.1 + 5.3 + 5.4) / 3.", ["5.1", "5.3", "5.4"], ["3"]),
        ("The sum, $9 million, was divided by 3.", ["$9 million"], ["3"]),
        ("Costs were $5 million, minus $1 million.", ["$5 million", "$1 million"], []),
        ("Of 48 sites, divided by 12 owners, some closed.", ["48", "12"], []),
        ("It is -5.5 + 3.5 = -2.0.", ["-5.5", "3.5", "-2.0"], []),
    ],
)
def test_written_calculations(text: str, checked: list[str], constants: list[str]) -> None:
    memo = read_memo(text)
    assert [number.text for number in memo.checked] == checked
    assert all(number.value is not None for number in memo.checked)
    skipped = [n.text for n in memo.numbers if n.skip is NotChecked.CONSTANT]
    assert skipped == constants


@pytest.mark.parametrize("text", ["Growth was 10-15%.", "It was $1.2B-$1.4B.", "A 4/5 share."])
def test_ranges_are_still_not_one_number(text: str) -> None:
    assert only(text).value is None


def test_a_column_for_periods_and_one_for_workings() -> None:
    table = (
        "| Metric | Value | Period | How derived |\n|---|---|---|---|\n"
        "| Mean | 5.3 | 2023 | mean of 2023 (5.1) and 2024 (5.5) |\n| Seats | 2024 | 2023 | |\n"
    )
    memo = read_memo(table)
    assert [(n.text, str(n.value), n.in_working) for n in memo.checked] == [
        ("5.3", "5.3", False),
        ("(5.1)", "5.1", True),
        ("(5.5)", "5.5", True),
        ("2024", "2024", False),
    ]


def test_a_date_stays_with_its_own_figure() -> None:
    text = "Loans fell from $90 million at the start of 2011 to $71 million at the end of 2013."
    first, second = read_memo(text).checked
    assert first.claim.endswith("$90 million at the start of 2011")
    assert second.claim == "to $71 million at the end of 2013"


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("Debt maturity lengthened to 10.8 years.", "10.8 years"),
        ("Days sales outstanding fell to 45 days in 2024.", "45 days"),
        ("The average remaining lease term is over 5 years.", "5 years"),
        ("The group has 14 months of cash.", "14 months"),
        ("The loans have a 5-year term.", "5-year"),
        ("The plant ran for 2.5 years.", "2.5 years"),
        ("The project took 36 months.", "36 months"),
    ],
)
def test_a_length_of_time_that_is_the_claim_is_checked(text: str, number: str) -> None:
    assert [n.text for n in read_memo(text).checked] == [number]


@pytest.mark.parametrize(
    "text",
    [
        "Sales for the 3 months ended June 30, 2024 are shown.",
        "Sales grew over 5 years.",
        "Cash fell over the last 12 months.",
        "Long-term debt fell in 3 years.",
        "The 10-year notes and the 5-year term loan were repaid.",
        "The plant closed 3 years ago.",
        "The 2024 quarter was strong.",
        "Debt maturities over the next 5 years are shown.",
        "The 12-month period was strong.",
    ],
)
def test_a_length_of_time_that_names_a_period_is_not_checked(text: str) -> None:
    assert read_memo(text).checked == ()
