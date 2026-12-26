"""Management reports: Actual, Budget, Variance, last year and year to date.

Every rule that lets a right number through has a wrong twin here that must stay unproven, with a
reply that calls everything "supported" and "same".
"""

from pathlib import Path

import pytest

from test_check import make_library
from test_match import careless
from veriquant import cli, report
from veriquant.columns import Version, read_column
from veriquant.memo import NotChecked, read_memo

ACCOUNTS = """Marlow Outdoor Group,,,,,,,,
Management accounts - November 2026,,,,,,,,
GBP'000,,,,,,,,
,,,,,,,,
,Nov-26,,,,Nov-25,YTD,,
,Actual,Budget,Var,Var %,Actual,Actual,Budget,Var
Retail,"2,314.4","2,450.0",(135.6),-5.5%,"2,208.1","24,870.3","25,100.0",(229.7)
Online,964.2,900.0,64.2,7.1%,771.3,"9,020.7","8,800.0",220.7
Total revenue,"4,466.2","4,450.0",16.2,0.4%,"4,022.3","45,996.8","45,800.0",196.8
Marketing,(268.3),(220.0),(48.3),22.0%,(201.2),"(2,611.9)","(2,400.0)",(211.9)
EBITDA,581.3,685.0,(103.7),-15.1%,480.6,"5,458.2","5,768.0",(309.8)
"""
SPENDING = """Department (USD),Budget,Actual,Variance,Variance %
Rent,96000,96000,0,0.0%
Software,38500,44900,6400,16.6%
Travel,22000,18340,-3660,-16.6%
"""
REGIONS = """GBP'000,Europe Actual,Europe Budget,Asia Actual,Asia Budget
Revenue,310.0,300.0,120.0,140.0
"""
DEBT = """GBP'000,30 Nov 2026,31 Oct 2026
Term loan,"(4,500)","(4,500)"
Net debt,"(2,658)","(2,385)"
"""
PACK = """Brightwater Linen Services
Income Statement - November 2026
USD. Variance: favorable / (unfavorable)

Line item,Nov 2026 Actual,Nov 2026 Budget,Var $,Var %,Nov 2025,YTD Actual,YTD Budget,YTD Prior Year
Hospitality,642800,705000,-62200,-8.8%,668200,7918600,8060000,7544300
Total revenue,2146000,2160000,-14000,-0.6%,2018300,23931700,23815000,22026100
Cost of service,1134800,1091000,-43800,-4.0%,1039400,12163800,11990000,11120000
Sales and marketing,84300,95000,10700,11.3%,79100,918800,1040000,846300
EBITDA,412600,473000,-60400,-12.8%,421900,5255500,5280000,4903500
"""
BOARD = """Board pack: Quarter 3 2026 (July to September)
All figures GBP 000; costs shown in brackets

GBP 000,Q3 Budget,Q3 Actual,Fav / (Adv),Q3 2025,YTD Actual,YTD Budget
Grocery,4350,4128,-222,3986,12410,12750
Total overheads,-1534,-1542,-8,-1418,-4592,-4570
Marketing,-180,-226,-46,-151,-598,-540
Net result of Asia,-180,-226,-46,-151,-598,-540
EBITDA,531,381,-150,409,1053,1370
"""
FLOW = """GBP 000,Q1,Q2,Q3,YTD
Capital expenditure,-310,-455,-682,-1447
Net cash movement,-504,-222,-912,-1638
"""
KPIS = """Measure,Q3 Target,Q2 2026,Q3 2026,Q3 2025
Waste (% of output),2.8%,3.4%,4.1%,3.3%
Average headcount,196,201,204,188
"""
HOTEL = """EUR 000,Aug 2026,Sep 2026,YTD
Food and beverage,468,389,3149
Gross operating profit,923,634,4634
"""
WARD = """Account (USD),Nov Budget,Nov Actual,FYTD Budget,FYTD Actual,FYTD Over/(Under)
Overtime,18000,31700,90000,138900,48900
"""
LOANS = """GBP 000,30 Sep 2026,30 Jun 2026
Trade creditors,"(1,094)","(1,501)"
Term loan,"(2,650)","(2,775)"
Revolving credit facility,(400),(250)
"""
NET_CASH = """GBP'000,30 Nov 2026,31 Oct 2026
Trade payables,"(4,500)","(4,500)"
Net debt,"(2,658)","(2,385)"
"""


def proven(tmp_path: Path, source: str, memo: str, *calculations: str) -> list[bool]:
    library = make_library(tmp_path, accounts=source)
    done = careless(memo, library, list(calculations))
    results = sorted(done.results, key=lambda result: result.number.id)
    return [result.status.value == "proven" for result in results]


RIGHT_AND_WRONG = [
    # the actual figure needs no word for it, the others do
    (ACCOUNTS, "Revenue for November was £4.47m.", "A3.1", True),
    (ACCOUNTS, "Revenue for November was £4.45m.", "A3.2", False),
    (ACCOUNTS, "Revenue for November was £4.02m.", "A3.5", False),
    (ACCOUNTS, "Revenue for November was £46.0m.", "A3.6", False),
    (ACCOUNTS, "EBITDA for November was £103.7k.", "A5.3", False),
    # year to date
    (ACCOUNTS, "Year to date, revenue is £46.0m.", "A3.6", True),
    (ACCOUNTS, "Year to date, revenue is £4.47m.", "A3.1", False),
    (ACCOUNTS, "Year to date, revenue is £45.8m.", "A3.7", False),
    # the direction of a variance
    (ACCOUNTS, "Retail was £136k behind budget.", "A1.3", True),
    (ACCOUNTS, "Retail was £136k ahead of budget.", "A1.3", False),
    (ACCOUNTS, "Online was £64k ahead of budget.", "A2.3", True),
    (ACCOUNTS, "Online was £64k short of budget.", "A2.3", False),
    (ACCOUNTS, "Revenue was 0.4% ahead of budget.", "A3.4", True),
    (ACCOUNTS, "Revenue was 0.4% behind budget.", "A3.4", False),
    (ACCOUNTS, "Marketing overspent by £48k.", "A4.3", True),
    (ACCOUNTS, "Marketing underspent by £48k.", "A4.3", False),
    (ACCOUNTS, "EBITDA was £104k below budget.", "A5.3", True),
    (ACCOUNTS, "EBITDA was £104k below last year.", "A5.3", False),
    (ACCOUNTS, "EBITDA was £310k below budget.", "A5.8", False),
    # here a positive variance means that more was spent
    (SPENDING, "Travel was $3,660 under budget.", "A3.3", True),
    (SPENDING, "Travel was $3,660 over budget.", "A3.3", False),
    (SPENDING, "Software was 16.6% over budget.", "A2.4", True),
    (SPENDING, "Software was 16.6% under budget.", "A2.4", False),
    (SPENDING, "Software was $6,400 under budget.", "subtract(A2.2, A2.1)", False),
    (SPENDING, "Rent was on budget at $96,000.", "A1.2", True),
    (SPENDING, "The software budget was $44,900.", "A2.2", False),
    # a column for a part of the business still has to be named
    (REGIONS, "Revenue in Europe was £310k.", "A1.1", True),
    (REGIONS, "Revenue was £310k.", "A1.1", False),
    # a debt in brackets is a debt, unless it could be net cash
    (DEBT, "Net debt was £2.7m.", "A2.1", True),
    (NET_CASH, "Net debt was £2.7m.", "A2.1", False),
    # "Var $" does not name its month, so its two figures are found by the sum
    (PACK, "Revenue was $14k short of budget.", "A2.3", True),
    (PACK, "Revenue was $14k ahead of budget.", "A2.3", False),
    (PACK, "Cost of service was $43.8k over budget.", "A3.3", True),
    (PACK, "Cost of service was $43.8k under budget.", "A3.3", False),
    (PACK, "Sales and marketing was $10.7k favorable.", "A4.3", True),
    (PACK, "Sales and marketing was $10.7k adverse.", "A4.3", False),
    (PACK, "Year to date, EBITDA is $25k behind plan.", "subtract(A5.6, A5.7)", True),
    (PACK, "Year to date, EBITDA is $25k ahead of plan.", "subtract(A5.6, A5.7)", False),
    (PACK, "EBITDA is $25k behind plan.", "subtract(A5.6, A5.7)", False),
    (PACK, "EBITDA of $413k missed plan.", "A5.1", True),
    (PACK, "EBITDA of $473k missed plan.", "A5.2", False),
    # "year to date" holds for its paragraph, and not for the next one
    (PACK, "Year to date it is healthier. EBITDA stands at $5.26m.", "A5.6", True),
    (PACK, "Year to date it is healthier. EBITDA stands at $413k.", "A5.1", False),
    (PACK, "Year to date it is healthier.\n\nEBITDA stands at $5.26m.", "A5.6", False),
    # costs in brackets, if the table says that they are costs
    (BOARD, "Overheads were £1.54m.", "A2.2", True),
    (BOARD, "Marketing was £180k.", "A3.1", False),
    (BOARD, "The net result of Asia was £226k.", "A4.2", False),
    (BOARD, "Marketing overspent by £46k.", "A3.3", True),
    (BOARD, "Marketing underspent by £46k.", "A3.3", False),
    (BOARD, "Grocery came in £222k light after the July delisting.", "A1.3", True),
    (BOARD, "Grocery came in £222k over after the July delisting.", "A1.3", False),
    (BOARD, "For the year to date, EBITDA is £1.05m.", "A5.5", True),
    (BOARD, "For the quarter, EBITDA is £1.05m.", "A5.5", False),
    (FLOW, "Cash is down £1.64m for the year to date.", "A2.4", True),
    (FLOW, "Cash is up £1.64m for the year to date.", "A2.4", False),
    (FLOW, "Year to date, capex totals £1.45m.", "A1.4", True),
    (FLOW, "In the third quarter, capex was £1.45m.", "A1.4", False),
    (HOTEL, "Year to date, GOP is €4.63m.", "A2.3", True),
    (HOTEL, "GOP in September was €4.63m.", "A2.3", False),
    (HOTEL, "GOP in September was €389k.", "A1.2", False),
    (HOTEL, "F&B in September was €389k.", "A1.2", True),
    (WARD, "Fiscal year to date, overtime is $48,900 over budget.", "A1.5", True),
    (WARD, "Fiscal year to date, overtime is $48,900 under budget.", "A1.5", False),
    (WARD, "Overtime in November was $138,900.", "A1.4", False),
    (LOANS, "The term loan stands at £2.65m.", "A2.1", True),
    (LOANS, "Trade creditors stand at £2.65m.", "A2.1", False),
    # the date of the start is not the date of the end, if the source has that start
    (KPIS, "Waste in Q3 was 4.1%.", "A1.3", True),
    (KPIS, "Waste in Q2 was 4.1%.", "A1.3", False),
    (KPIS, "Waste rose from last time to 4.1% in Q2.", "A1.3", False),
    (DEBT, "Net debt was £2.4m at the end of November.", "A2.2", False),
]


@pytest.mark.parametrize(("source", "memo", "calculation", "right"), RIGHT_AND_WRONG)
def test_a_right_number_and_its_wrong_twin(
    source: str, memo: str, calculation: str, right: bool, tmp_path: Path
) -> None:
    assert proven(tmp_path, source, memo, calculation) == [right]


@pytest.mark.parametrize(
    ("heading", "version", "year_to_date", "part"),
    [
        ("Nov-26 Actual", Version.ACTUAL, False, ""),
        ("Nov-26 Var %", Version.VARIANCE, False, ""),
        ("Variance vs budget", Version.VARIANCE, False, ""),
        ("YTD Budget", Version.PLAN, True, ""),
        ("FY26 Forecast", Version.PLAN, False, ""),
        ("Last year", Version.BEFORE, False, ""),
        ("Europe Actual", Version.ACTUAL, False, "Europe"),
        ("30 Nov 2026", None, False, ""),
    ],
)
def test_headings(heading: str, version: Version | None, year_to_date: bool, part: str) -> None:
    column = read_column(heading)
    assert (column.version, column.year_to_date, column.part) == (version, year_to_date, part)


@pytest.mark.parametrize(
    ("memo", "right"),
    [
        ("Travel came in low (-16.6%).", True),
        ("Travel came in high (+16.6%).", False),
    ],
)
def test_a_sign_inside_brackets(memo: str, right: bool, tmp_path: Path) -> None:
    (number,) = read_memo(memo).checked
    assert number.value is not None and not number.sign_unclear
    assert (number.value < 0) is right


@pytest.mark.parametrize("label", ["£'000", "($000)", "$000s", "GBP\u2019000"])
def test_a_unit_is_not_a_figure(label: str) -> None:
    memo = read_memo(f"| {label} | 2024 |\n|---|---|\n| Revenue | 431 |\n")
    assert [number.text for number in memo.checked] == ["431"]
    assert NotChecked.UNIT in {number.skip for number in memo.numbers}


@pytest.mark.parametrize("text", ["It cost $5,000.", "We sold 1.000 units.", "It rose by 000.5."])
def test_a_figure_is_not_a_unit(text: str) -> None:
    assert not any(number.skip is NotChecked.UNIT for number in read_memo(text).numbers)


def test_numbers_in_words_are_listed_and_keep_the_check_open(tmp_path: Path) -> None:
    library = make_library(tmp_path, accounts=SPENDING)
    memo = "The fund holds seven stocks and lost three investors. Travel was $3,660 under budget."
    done = careless(memo, library, ["A3.3"])
    assert [number.text for number in done.not_checked] == ["seven", "three"]
    assert done.results[0].status.value == "proven" and report.exit_code(done) == 3


@pytest.mark.parametrize(
    "text",
    [
        "The two segments grew.",
        "One of the plants closed.",
        "It took three months.",
        "Two of the three regions grew.",
    ],
)
def test_words_that_count_nothing_new(text: str) -> None:
    assert not [n.text for n in read_memo(text).numbers if n.skip is NotChecked.IN_WORDS]


def test_a_year_in_a_comparison_is_not_the_year_of_the_next_sentence(tmp_path: Path) -> None:
    source = "USD in millions,2023,2024\nRevenue,412.6,431.0\nCash,40.2,44.1\n"
    memo = "Revenue rose to $431.0 million, up from $412.6 million in 2023. Cash was $44.1 million."
    assert proven(tmp_path, source, memo, "A1.2", "A1.1", "A2.2")[2]
    other = "Revenue was $412.6 million in 2023. Cash was $44.1 million."
    assert not proven(tmp_path, source, other, "A1.1", "A2.2")[1]


def test_each_end_of_a_move_has_its_own_date(tmp_path: Path) -> None:
    memo = "Net debt rose to £2.7m from £2.4m at the end of October."
    assert proven(tmp_path, DEBT, memo, "A2.1", "A2.2") == [True, True]
    memo = "Net debt rose to £2.4m from £2.7m at the end of October."
    assert not all(proven(tmp_path, DEBT, memo, "A2.2", "A2.1"))


def test_the_workbook_example(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = Path(__file__).parents[1] / "examples" / "marlow-outdoor"
    monkeypatch.chdir(folder)
    args = ["check", "report.md", "--source", "accounts.xlsx", "--reply", "reply.json"]
    assert cli.main(args) == 4
    assert capsys.readouterr().out == (folder / "report.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("memo", "calculations", "right"),
    [
        ("Waste rose to 4.1%, up from 3.4% in Q2.", ("A1.3", "A1.2"), True),
        # the source has 3.3% for another quarter, so Q2 may be meant for both
        ("Waste rose to 4.1%, up from 3.3% in Q2.", ("A1.3", "A1.4"), False),
    ],
)
def test_the_time_of_the_start(
    memo: str, calculations: tuple[str, ...], right: bool, tmp_path: Path
) -> None:
    assert proven(tmp_path, KPIS, memo, *calculations)[0] is right


@pytest.mark.parametrize(
    ("memo", "right"),
    [
        ("Net sales were £4.13m, 3.6% ahead of Q3 2025. EBITDA was £381k.", True),
        ("Net sales were £3.99m in Q3 2025. EBITDA was £381k.", False),
    ],
)
def test_a_quarter_that_is_only_compared_with(memo: str, right: bool, tmp_path: Path) -> None:
    first = "A1.2" if right else "A1.4"
    growth = ["subtract(A1.2, A1.4), divide(#0, A1.4)"] if right else []
    assert proven(tmp_path, BOARD, memo, first, *growth, "A5.2")[-1] is right
