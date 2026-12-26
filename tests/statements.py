"""True statements about invented tables, each with the cells that show it.

They measure two things: how many right numbers are proven, and whether a neighbour's number in
the same words is proven too.
"""

INCOME = """\
Harbor Tools consolidated statements of income (USD in millions),2022,2023,2024
Net sales,388.4,412.6,431.0
Cost of sales,(240.1),(251.7),(258.6)
Gross profit,148.3,160.9,172.4
Selling and administrative expenses,(106.4),(113.5),(119.8)
Operating income,41.9,47.4,52.6
Interest expense,(3.0),(3.2),(3.5)
Income tax expense,(9.4),(10.4),(12.0)
Net income,29.5,33.8,37.1
Diluted earnings per share,1.48,1.71,1.88
Weighted average diluted shares,19.9,19.8,19.7
"""
QUARTERS = """\
USD in millions,Q1 2024,Q2 2024,Q3 2024,Q4 2024,Q3 2023,2024
Revenue,101.3,105.2,108.4,116.1,98.0,431.0
Operating income,12.0,12.6,13.3,14.7,11.9,52.6
"""
BALANCE = """\
Balance sheet (USD in millions),"December 31, 2024","December 31, 2023"
Cash and cash equivalents,61.0,48.5
Total current assets,210.0,190.0
Total assets,540.0,512.0
Long-term debt,150.0,170.0
Total debt,165.0,182.0
Total shareholders' equity,250.0,231.0
"""
CASH = """\
USD in millions,2024,2023
Net cash provided by operating activities,58.0,51.0
Purchases of property and equipment,(21.0),(19.0)
Dividends paid,(10.0),(9.0)
Repayment of long-term debt,(20.0),(15.0)
Net increase (decrease) in cash,12.5,(4.0)
"""
SEGMENTS = """\
Segment results (USD in millions),2024,2023
Tools,,
Net sales,280.0,270.0
Operating income,40.0,37.0
Hardware,,
Net sales,151.0,142.6
Operating income,12.6,10.4
Total net sales,431.0,412.6
"""
REGIONS = """\
USD in millions,Europe,Asia,Americas,Total
2023,90.0,60.0,262.6,412.6
2024,95.0,70.0,266.0,431.0
"""
NOTES = """\
# Notes
Net sales in 2024 were $431.0 million, compared with $412.6 million in 2023.
We had 1,250 employees at the end of 2024, up from 1,190 a year earlier.
The weighted average interest rate on long-term debt was 5.2% in 2024.
Capital expenditures rose to $21.0 million in 2024 from $19.0 million in 2023.
"""
TWO_LENGTHS = """\
Results of operations (USD in millions),Three months ended June 30,,Six months ended June 30,
,2024,2023,2024,2023
Revenue,105.2,99.0,206.5,193.0
Net income,9.1,8.0,17.9,15.6
"""


def growth(new: str, old: str) -> str:
    return f"subtract({new}, {old}), divide(#0, {old})"


STATEMENTS = [
    (
        {"inc": INCOME},
        "Net sales rose 4.5% to $431.0 million in 2024.",
        [growth("A1.3", "A1.2"), "A1.3"],
    ),
    (
        {"inc": INCOME},
        "Revenue grew 4.5% in 2024, from $412.6 million to $431.0 million.",
        [growth("A1.3", "A1.2"), "A1.2", "A1.3"],
    ),
    (
        {"inc": INCOME},
        "Sales were $431.0 million in 2024, up 4.5% from the year before.",
        ["A1.3", growth("A1.3", "A1.2")],
    ),
    (
        {"inc": INCOME},
        "Net profit increased by $3.3 million to $37.1 million.",
        ["subtract(A8.3, A8.2)", "A8.3"],
    ),
    (
        {"inc": INCOME},
        "Operating margin improved to 12.2% in 2024 from 11.5% in 2023.",
        ["divide(A5.3, A1.3)", "divide(A5.2, A1.2)"],
    ),
    (
        {"inc": INCOME},
        "Gross margin was 40.0%, up 1.0 percentage points.",
        ["divide(A3.3, A1.3)", "divide(A3.3, A1.3), divide(A3.2, A1.2), subtract(#0, #1)"],
    ),
    (
        {"inc": INCOME},
        "Cost of sales was $258.6 million, or 60.0% of sales.",
        ["A2.3", "divide(A2.3, A1.3)"],
    ),
    (
        {"inc": INCOME},
        "Interest expense climbed to $3.5 million and tax to $12.0 million.",
        ["A6.3", "A7.3"],
    ),
    (
        {"inc": INCOME},
        "The company earned $37.1 million, or $1.88 per diluted share, in 2024.",
        ["A8.3", "A9.3"],
    ),
    (
        {"inc": INCOME},
        "Net sales grew at a compound annual rate of 5.3% from 2022 to 2024.",
        ["growth_rate(A1.1, A1.3, 2)"],
    ),
    ({"inc": INCOME}, "Net sales grew 11.0% from 2022 to 2024.", [growth("A1.3", "A1.1")]),
    (
        {"inc": INCOME},
        "Over the past two years, revenue has grown by 11.0%.",
        [growth("A1.3", "A1.1")],
    ),
    ({"inc": INCOME}, "Net income has risen 25.8% since 2022.", [growth("A8.3", "A8.1")]),
    (
        {"inc": INCOME},
        "Average net sales for 2022 to 2024 were $410.7 million.",
        ["add(A1.1, A1.2), add(#0, A1.3), divide(#1, 3)"],
    ),
    ({"inc": INCOME}, "EPS came to $1.88, against $1.71 a year earlier.", ["A9.3", "A9.2"]),
    (
        {"inc": INCOME},
        "In 2023, net sales were $412.6 million and net income was $33.8 million.",
        ["A1.2", "A8.2"],
    ),
    (
        {"inc": INCOME},
        "Net income was $37.1, $33.8 and $29.5 million in 2024, 2023 and 2022.",
        ["A8.3", "A8.2", "A8.1"],
    ),
    (
        {"inc": INCOME},
        "Selling and administrative expenses rose 5.6% to $119.8 million.",
        [growth("A4.3", "A4.2"), "A4.3"],
    ),
    (
        {"inc": INCOME},
        "# 2024 results\n\nSales reached $431.0 million. Operating income of $52.6 "
        "million was 11.0% higher than the $47.4 million of 2023.",
        ["A1.3", "A5.3", growth("A5.3", "A5.2"), "A5.2"],
    ),
    (
        {"inc": INCOME},
        "| USD in millions | 2024 | 2023 | Change |\n|---|---|---|---|\n| Net sales | "
        "431.0 | 412.6 | 4.5% |\n| Net income | 37.1 | 33.8 | 9.8% |\n",
        ["A1.3", "A1.2", growth("A1.3", "A1.2"), "A8.3", "A8.2", growth("A8.3", "A8.2")],
    ),
    (
        {"q": QUARTERS},
        "Revenue was $108.4 million in Q3 2024, up 10.6% from a year earlier and 3.0% "
        "from the previous quarter.",
        ["A1.3", growth("A1.3", "A1.5"), growth("A1.3", "A1.2")],
    ),
    ({"q": QUARTERS}, "Revenue for the full year was $431.0 million.", ["A1.6"]),
    (
        {"q": QUARTERS},
        "Fourth-quarter revenue was $116.1 million, or 26.9% of the year's total.",
        ["A1.4", "divide(A1.4, A1.6)"],
    ),
    (
        {"q": QUARTERS},
        "Revenue rose every quarter in 2024, from $101.3 million in the first to "
        "$116.1 million in the fourth.",
        ["A1.1", "A1.4"],
    ),
    (
        {"q": QUARTERS},
        "Operating income was $52.6 million in 2024, with $14.7 million in the fourth quarter.",
        ["A2.6", "A2.4"],
    ),
    ({"q": QUARTERS}, "First-half revenue was $206.5 million in 2024.", ["add(A1.1, A1.2)"]),
    ({"b": BALANCE}, "Cash was $61.0 million at the end of 2024.", ["A1.1"]),
    (
        {"b": BALANCE},
        "It held $61.0 million in cash at year-end, $12.5 million more than a year earlier.",
        ["A1.1", "subtract(A1.1, A1.2)"],
    ),
    ({"b": BALANCE}, "Total debt fell from $182.0 million to $165.0 million.", ["A5.2", "A5.1"]),
    (
        {"b": BALANCE},
        "Long-term debt was reduced by $20.0 million to $150.0 million in 2024.",
        ["subtract(A4.1, A4.2)", "A4.1"],
    ),
    ({"b": BALANCE}, "Net debt was $104.0 million at December 31, 2024.", ["subtract(A5.1, A1.1)"]),
    (
        {"b": BALANCE},
        "Shareholders' equity was $250.0 million, or 46.3% of total assets, in 2024.",
        ["A6.1", "divide(A6.1, A3.1)"],
    ),
    ({"b": BALANCE, "inc": INCOME}, "Return on equity was 14.8% in 2024.", ["divide(B8.3, A6.1)"]),
    (
        {"b": BALANCE, "inc": INCOME},
        "Return on average equity was 15.4% in 2024.",
        ["add(A6.1, A6.2), divide(#0, 2), divide(B8.3, #1)"],
    ),
    (
        {"b": BALANCE, "inc": INCOME},
        "Debt was 3.1 times operating income in 2024.",
        ["divide(A5.1, B5.3)"],
    ),
    (
        {"c": CASH},
        "Operating activities generated $58.0 million of cash in 2024, up $7.0 million.",
        ["A1.1", "subtract(A1.1, A1.2)"],
    ),
    (
        {"c": CASH},
        "The company spent $21.0 million on property and equipment and paid $10.0 "
        "million in dividends in 2024.",
        ["A2.1", "A3.1"],
    ),
    (
        {"c": CASH},
        "Long-term debt fell by $20.0 million in 2024 as the company repaid loans.",
        ["A4.1"],
    ),
    ({"c": CASH}, "Cash increased by $12.5 million in 2024.", ["A5.1"]),
    ({"c": CASH}, "Free cash flow was $37.0 million in 2024.", ["add(A1.1, A2.1)"]),
    (
        {"c": CASH},
        "Capital expenditures increased 10.5% to $21.0 million.",
        [growth("A2.1", "A2.2"), "A2.1"],
    ),
    (
        {"s": SEGMENTS},
        "Tools sales were $280.0 million in 2024, or 65.0% of net sales.",
        ["A1.1", "divide(A1.1, A5.1)"],
    ),
    (
        {"s": SEGMENTS},
        "The Hardware segment grew 5.9% to $151.0 million.",
        [growth("A3.1", "A3.2"), "A3.1"],
    ),
    (
        {"s": SEGMENTS},
        "Operating income in Hardware rose to $12.6 million from $10.4 million.",
        ["A4.1", "A4.2"],
    ),
    ({"s": SEGMENTS}, "Hardware's operating margin was 8.3% in 2024.", ["divide(A4.1, A3.1)"]),
    (
        {"r": REGIONS},
        "Europe had sales of $95.0 million in 2024 and Asia $70.0 million.",
        ["A2.1", "A2.2"],
    ),
    ({"r": REGIONS}, "Asia grew 16.7% in 2024.", [growth("A2.2", "A1.2")]),
    ({"r": REGIONS}, "The Americas made up 61.7% of sales in 2024.", ["divide(A2.3, A2.4)"]),
    ({"r": REGIONS}, "Total sales were $431.0 million in 2024.", ["A2.4"]),
    ({"t": NOTES}, "The company had 1,250 employees at the end of 2024.", ["A3.1"]),
    ({"t": NOTES}, "Headcount rose by 60 to 1,250 in 2024.", ["subtract(A3.1, A3.2)", "A3.1"]),
    (
        {"t": NOTES},
        "Net sales rose 4.5% to $431.0 million in 2024.",
        [growth("A2.1", "A2.2"), "A2.1"],
    ),
    ({"t": NOTES}, "In 2023, net sales were $412.6 million.", ["A2.2"]),
    (
        {"t": NOTES},
        "Capital spending rose 10.5% to $21.0 million in 2024.",
        [growth("A5.1", "A5.2"), "A5.1"],
    ),
    ({"t": NOTES}, "The average rate on long-term debt was 5.2%.", ["A4.1"]),
    (
        {"qt": TWO_LENGTHS},
        "Revenue rose 6.3% to $105.2 million in the second quarter of 2024.",
        [growth("A1.1", "A1.2"), "A1.1"],
    ),
    (
        {"qt": TWO_LENGTHS},
        "For the first six months of 2024, revenue was $206.5 million, up 7.0%.",
        ["A1.3", growth("A1.3", "A1.4")],
    ),
    (
        {"qt": TWO_LENGTHS},
        "# Second quarter of 2024\n\nRevenue was $105.2 million. Net income was $9.1 "
        "million, compared with $8.0 million a year ago.",
        ["A1.1", "A2.1", "A2.2"],
    ),
    (
        {"inc": INCOME, "s": SEGMENTS},
        "Tools contributed $40.0 million to operating income of $52.6 million in 2024.",
        ["B2.1", "A5.3"],
    ),
    (
        {"inc": INCOME},
        "Net sales increased by $18.4 million, or 4.5%, and net income by $3.3 million, or 9.8%.",
        [
            "subtract(A1.3, A1.2)",
            growth("A1.3", "A1.2"),
            "subtract(A8.3, A8.2)",
            growth("A8.3", "A8.2"),
        ],
    ),
    (
        {"inc": INCOME},
        "Gross profit was $172.4 million and operating income $52.6 million in 2024, "
        "both higher than in 2023.",
        ["A3.3", "A5.3"],
    ),
    ({"inc": INCOME}, "The tax rate was 24.4% in 2024.", ["add(A8.3, A7.3), divide(A7.3, #0)"]),
    ({"inc": INCOME}, "Expenses other than cost of sales were $119.8 million.", ["A4.3"]),
    (
        {"inc": INCOME},
        "2024 was a record year: net sales passed $430 million for the first time.",
        ["A1.3"],
    ),
]
