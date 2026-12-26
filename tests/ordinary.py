"""Ordinary sentences, each true or false, that a careless model answers with the cells below.

Each group is a rule that once stopped right numbers. The false ones show that the rule still
stops what it was made for. In a false statement at least one number must not be proven.
"""

from statements import growth

LEASES = """\
"Future minimum lease commitments (USD in millions)",Amount
2008,12.4
2009,10.1
2010,8.0
Thereafter,20.5
Total,51.0
"""

EQUITY_PLANS = """\
"Equity compensation plan information, December 31, 2013",Number of securities to be \
issued,Weighted-average exercise price ($),Number remaining available
Equity compensation plans approved by security holders,"4,210,300",31.20,"9,870,000"
Equity compensation plans not approved by security holders,"120,000",18.40,-
Total,"4,330,300",30.85,"9,870,000"
"""

PENSION = """\
Pension plan (USD in millions),2013,2012
Fair value of plan assets,812.0,745.0
Projected benefit obligation,940.0,1015.0
Employer contributions,35.0,42.0
"""

PROGRAM = """\
Capital program (USD in millions),2014,2013
Drilling program,310.0,275.0
Pipeline,95.0,120.0
"""

BUDGET = """\
USD in millions,2024 Budget,2024 Actual
Revenue,440.0,431.0
Capital spending,30.0,27.5
"""

FORECAST = """\
USD in millions,2024,2025
Revenue,431.0,455.0
Forecast revenue,440.0,470.0
"""

YEARS = """\
USD in millions,2007,2008,2013,2014,2015
Net sales,300.0,330.0,412.6,431.0,452.0
Operating income,30.0,36.3,47.4,52.6,61.0
"""

NO_UNIT = """\
,2013,2012
Net earnings,214.0,198.0
Average shares outstanding,107.0,110.0
Earnings per share,2.00,1.80
Dividends per share,0.84,0.76
Capital expenditures,96.0,88.0
"""

OPTIONS = """\
,Shares,Weighted-average price
Outstanding at start of year,"1,240",22.15
Granted,310,30.40
Outstanding at end of year,"1,400",24.05
"""

BY_PRODUCT = """\
"Revenues by product (USD in millions)",2014,2013
Freight revenues,780.0,741.0
Other revenues,45.0,43.0
Total,825.0,784.0
"""

OBLIGATIONS = """\
"Contractual obligations, December 31, 2012 (USD in millions)",Total,Less than 1 year,1-3 \
years,After 5 years
Long-term debt,900.0,50.0,250.0,600.0
Operating leases,140.0,30.0,50.0,60.0
Purchase obligations,75.0,60.0,15.0,-
Total,1115.0,140.0,315.0,660.0
"""

SWAPS = """\
USD in millions,Interest rate,"December 31, 2013 asset fair value"
Interest rate swaps,2.45%,18.4
Fuel contracts,3.10%,6.2
"""

RETURNS_DOWN = """\
"Value of $100 invested",Marlow,S&P 500,Peer group
2010,100.0,100.0,100.0
2013,138.2,157.0,144.5
"""

RESULTS = """\
# Results
Service revenue was $209 million in 2014, up 6.4% from 2013, because of new contracts.
Interest expense dropped 33.2% to $14.1 million in 2014.
Equipment revenue was $88 million in 2014, down 3.1% from 2013.
"""

LOANS = """\
USD in millions,Carrying value,Fair value
Loans held,4200.0,5013.0
Deposits,3100.0,3112.0
"""

LOSSES = """\
USD in millions,2014,2013
Accumulated other comprehensive loss,(182.0),(145.0)
Net income (loss),24.0,(16.0)
"""

AWARDS = """\
"Stock-based compensation (USD in millions)",2014,2013
Stock options,14.0,13.0
Restricted units,31.0,27.0
Performance shares,5.0,6.0
Total,50.0,46.0
"""

AWARDS_AFTER_TAX = """\
"Stock-based compensation expense (USD in millions)",2014,2013
Total expense,50.0,46.0
Tax benefit,(18.0),(16.0)
"Total expense, net of tax",32.0,30.0
"""

AVERAGES = """\
"Gross and average loans (USD in millions)",2014,2013
Commercial loans,"4,310.0","4,020.0"
Average commercial loans,"4,150.0","3,900.0"
Consumer loans,"2,200.0","2,350.0"
"""

RIGS = """\
"Active rigs, end of year",2010,2011,2012,2013
Rigs,294,301,280,268
"""

NO_UNIT_LONG = """\
,2013,2012
Net revenues,"3,214.0","3,010.0"
Net earnings,214.0,198.0
Average shares outstanding,"107,000","110,000"
Basic,2.00,1.80
Diluted,1.96,1.77
Cash dividends declared,0.84,0.76
Stock price at year end,52.10,44.75
Employees,"8,400","8,100"
"""

NO_UNIT_QUARTERS = """\
,First quarter,Second quarter
Sales,801.0,815.0
Net earnings,52.0,55.0
Market price - high,49.50,53.25
Market price - low,43.10,47.20
Earnings per share,0.48,0.51
"""

REPURCHASES = """\
Period,Total number of shares purchased,Average price paid per share,Approximate value that may \
yet be purchased
October 2013,"410,000",50.12,212.0
November 2013,"380,000",51.40,192.5
"""

RETURNED = """\
USD in billions,2013,2014
Capital returned to shareholders,3.6,4.3
Revenue,21.0,22.4
"""

PLANS_IN_TEXT = """\
# Benefit plans
Under the 2010 equity incentive plan, compensation expense was $14.2 million in 2013 and the \
plan had 2,100 participants.
The company expects to contribute $30 million to its pension plan in 2014; contributions were \
$35 million in 2013.
Capital commitments under the vessel program were $88 million at December 31, 2013.
Our 2014 budget calls for capital spending of $120 million, after $104 million in 2013.
"""

DEFICITS = """\
USD in millions,December 31 2013,December 31 2012
Unrecognized tax benefits,(41.0),(36.5)
Net operating loss,(58.0),(71.0)
Pension deficit,(128.0),(270.0)
"""

SEGMENT_COLUMNS = """\
USD in millions,Tools,Hardware,Total
Net sales 2014,280.0,151.0,431.0
Net sales 2013,270.0,142.6,412.6
"""

PAYMENTS = """\
"Payments due by period (USD in millions)",2013,2014,2015,Thereafter,Total
Debt,50.0,125.0,125.0,600.0,900.0
Leases,30.0,25.0,25.0,60.0,140.0
Total,80.0,150.0,150.0,660.0,1040.0
"""

RETURNS_ACROSS = """\
"Comparison of cumulative total return",12/31/2010,12/31/2011,12/31/2012,12/31/2013
Marlow,100.00,118.40,126.10,138.20
S&P 500 Index,100.00,102.10,118.45,156.80
Peer Group,100.00,108.90,120.30,144.50
"""

SPENDING = """\
"Capital program and spending plan (USD in millions)",2010,2011,2012
Vessels,120.0,88.0,140.0
Terminals,30.0,42.0,61.0
Total,150.0,130.0,201.0
"""
LIQUIDITY = """\
# Liquidity
Cash provided by operations rose to $209 million in 2012 from $180 million in 2011, an increase \
of 16.1%.
Receivables declined 12.5% to $70 million at December 31, 2012, and inventories were up $6 \
million, or 4.1%, to $152 million.
The board approved a repurchase plan of $500 million in 2011, of which $320 million had been \
used by the end of 2012.
"""
DEBTS = """\
Debt (USD in millions),2012,2011
Senior notes,800.0,650.0
Term loan,200.0,250.0
Total,1000.0,900.0
Less current portion,(50.0),(40.0)
Long-term debt,950.0,860.0
"""
TAX_BENEFITS = """\
Unrecognized tax benefits (USD in millions),2012,2011
Balance at January 1,33.0,28.0
Additions for current year,6.0,7.5
Settlements,(4.0),(2.5)
Balance at December 31,35.0,33.0
"""
UNITS = """\
,Units,Weighted-average grant date fair value
Nonvested at January 1,"1,200",41.50
Granted,450,52.20
Vested,(380),39.80
Nonvested at December 31,"1,270",45.90
"""
HEDGES = """\
USD in millions,Notional amount,Fair value,Weighted-average rate
Swaps,400.0,(12.5),3.4%
Caps,150.0,2.1,4.0%
"""

ORDINARY = [
    # plans and budgets
    (
        {"l": LEASES},
        "Lease commitments total $51.0 million, of which $12.4 million is due in 2008.",
        ["A5.1", "A1.1"],
        True,
    ),
    (
        {"l": LEASES},
        "The company plans to renew its leases. Future minimum lease payments are "
        "$51.0 million in total.",
        ["A5.1"],
        True,
    ),
    (
        {"c": EQUITY_PLANS},
        "Under the equity compensation plans, 4,330,300 securities are to be "
        "issued at an average exercise price of $30.85.",
        ["A3.1", "A3.2"],
        True,
    ),
    (
        {"p": PENSION},
        "Pension plan assets rose 9.0% to $812.0 million in 2013.",
        [growth("A1.1", "A1.2"), "A1.1"],
        True,
    ),
    (
        {"p": PENSION},
        "The projected benefit obligation fell to $940.0 million in 2013.",
        ["A2.1"],
        True,
    ),
    (
        {"g": PROGRAM},
        "The drilling program cost $310.0 million in 2014.",
        ["A1.1"],
        True,
    ),
    (
        {"s": YEARS},
        "Net sales were $431.0 million in 2014, while management set a budget for next year.",
        ["A1.4"],
        True,
    ),
    (
        {"s": YEARS},
        "Net sales were $431.0 million in 2014, and the new target is under review.",
        ["A1.4"],
        True,
    ),
    (
        {"b": BUDGET},
        "Revenue was $440.0 million in 2024.",
        ["A1.1"],
        False,
    ),
    (
        {"b": BUDGET},
        "Revenue was $440.0 million in 2024, short of the plan.",
        ["A1.1"],
        False,
    ),
    (
        {"b": BUDGET},
        "Budgeted revenue was $431.0 million in 2024.",
        ["A1.2"],
        False,
    ),
    (
        {"b": BUDGET},
        "The budget for revenue was $440.0 million in 2024.",
        ["A1.1"],
        True,
    ),
    (
        {"b": BUDGET},
        "Revenue was $431.0 million in 2024, below the budget of $440.0 million.",
        ["A1.2", "A1.1"],
        True,
    ),
    (
        {"f": FORECAST},
        "Revenue was $440.0 million in 2024.",
        ["A2.1"],
        False,
    ),
    (
        {"t": PLANS_IN_TEXT},
        "Compensation expense for equity awards was $14.2 million in 2013.",
        ["A2.1"],
        True,
    ),
    (
        {"t": PLANS_IN_TEXT},
        "Pension contributions were $35 million in 2013.",
        ["A3.2"],
        True,
    ),
    (
        {"t": PLANS_IN_TEXT},
        "Capital commitments were $88 million at the end of 2013.",
        ["A4.1"],
        True,
    ),
    (
        {"t": PLANS_IN_TEXT},
        "Capital spending was $120 million in 2014.",
        ["A5.1"],
        False,
    ),
    (
        {"t": PLANS_IN_TEXT},
        "Pension contributions were $30 million in 2014.",
        ["A3.1"],
        False,
    ),
    (
        {"b": BUDGET},
        "| Item | Budget | Actual |\n"
        "|---|---|---|\n"
        "| Revenue | $440.0 million | $431.0 million |\n",
        ["A1.1", "A1.2"],
        True,
    ),
    (
        {"b": BUDGET},
        "| Item | Budget | Actual |\n"
        "|---|---|---|\n"
        "| Revenue | $431.0 million | $440.0 million |\n",
        ["A1.2", "A1.1"],
        False,
    ),
    # tables in the memo
    (
        {"s": YEARS},
        "| Finding | Period | Figure | Evidence |\n"
        "|---|---|---|---|\n"
        "| Net sales grew | 2013 to 2015 | 9.5% | income statement |\n"
        "| Operating income grew | 2013 to 2015 | 28.7% | income statement |\n",
        [growth("A1.5", "A1.3"), growth("A2.5", "A2.3")],
        True,
    ),
    (
        {"s": YEARS},
        "| Item | Period | Growth per year |\n|---|---|---|\n| Net sales | 2013 to 2015 | 4.7% |\n",
        ["growth_rate(A1.3, A1.5, 2)"],
        True,
    ),
    (
        {"s": YEARS},
        "| Year | Item | Value |\n"
        "|---|---|---|\n"
        "| 2014 | Operating income | $52.6 million |\n"
        "| 2015 | Operating income | $61.0 million |\n",
        ["A2.4", "A2.5"],
        True,
    ),
    (
        {"s": YEARS},
        "| Year | Item | Value |\n|---|---|---|\n| 2014 | Operating income | $431.0 million |\n",
        ["A1.4"],
        False,
    ),
    (
        {"s": YEARS},
        "| Item | As of | Value |\n|---|---|---|\n| Net sales | 2015 | $431.0 million |\n",
        ["A1.4"],
        False,
    ),
    (
        {"s": YEARS},
        "| Item | Change | Period |\n|---|---|---|\n| Net sales | -9.5% | 2013 to 2015 |\n",
        [growth("A1.5", "A1.3")],
        False,
    ),
    (
        {"s": YEARS},
        "| Measure | Period | Change |\n"
        "|---|---|---|\n"
        "| Net sales | 2013 to 2015 | 9.5% |\n"
        "| Operating income | 2008 vs 2007 | 21.0% |\n",
        [growth("A1.5", "A1.3"), growth("A2.2", "A2.1")],
        True,
    ),
    (
        {"s": YEARS},
        "| Period | Measure | Growth |\n"
        "|---|---|---|\n"
        "| 2013 to 2015 | Net sales | 9.5% |\n"
        "| 2014 vs 2013 | Operating income | 11.0% |\n",
        [growth("A1.5", "A1.3"), growth("A2.4", "A2.3")],
        True,
    ),
    (
        {"s": YEARS},
        "| Metric | Years | Value | How |\n"
        "|---|---|---|---|\n"
        "| Net sales growth | 2013-2015 | 9.5% | (452.0 - 412.6) / 412.6 |\n",
        [growth("A1.5", "A1.3"), "A1.5", "A1.3", "A1.3"],
        True,
    ),
    (
        {"s": YEARS},
        "| Metric | Period | Value |\n"
        "|---|---|---|\n"
        "| Net sales increase | 2013 to 2015 | $39.4 million |\n",
        ["subtract(A1.5, A1.3)"],
        True,
    ),
    (
        {"s": YEARS},
        "| Measure | Period | Change |\n|---|---|---|\n| Net sales | 2014 to 2015 | 9.5% |\n",
        [growth("A1.5", "A1.3")],
        False,
    ),
    (
        {"s": YEARS},
        "| Measure | Period | Change |\n|---|---|---|\n| Net sales | 2008 vs 2007 | 9.5% |\n",
        [growth("A1.5", "A1.3")],
        False,
    ),
    (
        {"s": YEARS},
        "| Measure | Period | Change |\n"
        "|---|---|---|\n"
        "| Operating income | 2013 to 2015 | 9.5% |\n",
        [growth("A1.5", "A1.3")],
        False,
    ),
    (
        {"s": YEARS},
        "| Period | Measure | Value |\n|---|---|---|\n| 2014 | Net sales | $412.6 million |\n",
        ["A1.3"],
        False,
    ),
    (
        {"s": YEARS},
        "| Period | Measure | Value |\n|---|---|---|\n| 2014 | Net sales | $431.0 million |\n",
        ["A1.4"],
        True,
    ),
    (
        {"s": YEARS},
        "| Measure | Period | Growth per year |\n"
        "|---|---|---|\n"
        "| Net sales | 2013 to 2015 | 9.5% |\n",
        [growth("A1.5", "A1.3")],
        False,
    ),
    # tables without a unit
    (
        {"m": NO_UNIT},
        "Net earnings were $214.0 million in 2013, or $2.00 per share. Dividends "
        "were $0.84 per share.",
        ["A1.1", "A3.1", "A4.1"],
        True,
    ),
    (
        {"m": NO_UNIT},
        "Net earnings rose to $214.0 million in 2013. Average shares outstanding "
        "were 107.0 million.",
        ["A1.1", "A2.1"],
        True,
    ),
    (
        {"m": NO_UNIT},
        "Capital expenditures were $96.0 million in 2013. The dividend was 84 cents per share.",
        ["A5.1", "A4.1"],
        True,
    ),
    (
        {"m": NO_UNIT},
        "Net earnings were $214.0 million in 2013 and earnings per share $2.00.",
        ["A1.1", "A3.1"],
        True,
    ),
    (
        {"m": NO_UNIT},
        "Net earnings were $214.0 million in 2013 and capital expenditures $96.0 thousand.",
        ["A1.1", "A5.1"],
        False,
    ),
    (
        {"m": NO_UNIT},
        "Earnings per share were $2.00 million in 2013.",
        ["A3.1"],
        False,
    ),
    (
        {"m": NO_UNIT},
        "Net earnings were $214.0 billion in 2013. Capital expenditures were $96.0 million.",
        ["A1.1", "A5.1"],
        False,
    ),
    (
        {"m": NO_UNIT},
        "Net earnings were $214.0 per share in 2013.",
        ["A1.1"],
        False,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net revenues were $3,214.0 million in 2013 and net earnings $214.0 "
        "million. The average number of shares was 107.0 million.",
        ["A1.1", "A2.1", "A3.1"],
        True,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings were $214.0 million in 2013, or $1.96 per diluted share, and "
        "dividends were $0.84 per share.",
        ["A2.1", "A5.1", "A6.1"],
        True,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings were $214.0 million in 2013. The stock price was $52.10 at year end.",
        ["A2.1", "A7.1"],
        True,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings were $214.0 million in 2013. Dividends were 84 cents per share.",
        ["A2.1", "A6.1"],
        True,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings were $214.0 million in 2013. The company had 8,400 employees.",
        ["A2.1", "A8.1"],
        True,
    ),
    (
        {"m": NO_UNIT_QUARTERS},
        "Sales were $815.0 million in the second quarter, and the share price "
        "ranged from $47.20 to $53.25.",
        ["A1.2", "A4.2", "A3.2"],
        True,
    ),
    (
        {"r": REPURCHASES},
        "In October 2013 the company bought 410,000 shares at an average price of "
        "$50.12. Shares worth up to $212.0 million may yet be purchased.",
        ["A1.1", "A1.2", "A1.3"],
        True,
    ),
    (
        {"o": OPTIONS},
        "There were 1.4 million options outstanding at the end of the year, at an "
        "average price of $24.05.",
        ["A3.1", "A3.2"],
        True,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings were $2.00 million in 2013.",
        ["A4.1"],
        False,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net revenues were $3,214.0 million in 2013. Net earnings were $214.0 thousand.",
        ["A1.1", "A2.1"],
        False,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net revenues were $3,214.0 million in 2013. The stock price was $52.10 million.",
        ["A1.1", "A7.1"],
        False,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings were $214.0 a share in 2013.",
        ["A2.1"],
        False,
    ),
    # rows called "Total"
    (
        {"r": BY_PRODUCT},
        "Total revenue was $825.0 million in 2014.",
        ["A3.1"],
        True,
    ),
    (
        {"r": BY_PRODUCT},
        "Revenue rose 5.2% to $825.0 million in 2014.",
        [growth("A3.1", "A3.2"), "A3.1"],
        True,
    ),
    (
        {"o": OBLIGATIONS},
        "Contractual obligations were $1,115.0 million at December 31, 2012, of "
        "which $140.0 million was due within one year.",
        ["A4.1", "A4.2"],
        True,
    ),
    (
        {"o": OBLIGATIONS},
        "Total obligations at the end of 2012 came to $1,115.0 million.",
        ["A4.1"],
        True,
    ),
    (
        {"a": AWARDS},
        "Stock-based compensation was $50.0 million in 2014.",
        ["A4.1"],
        True,
    ),
    (
        {"l": LEASES},
        "Minimum lease commitments were $51.0 million.",
        ["A5.1"],
        True,
    ),
    (
        {"r": BY_PRODUCT},
        "Other revenue was $825.0 million in 2014.",
        ["A3.1"],
        False,
    ),
    (
        {"r": BY_PRODUCT},
        "Freight revenue was $825.0 million in 2014.",
        ["A3.1"],
        False,
    ),
    (
        {"o": OBLIGATIONS},
        "Purchase obligations were $1,115.0 million at December 31, 2012.",
        ["A4.1"],
        False,
    ),
    (
        {"o": OBLIGATIONS},
        "Operating leases were $1,115.0 million at December 31, 2012.",
        ["A4.1"],
        False,
    ),
    (
        {"a": AWARDS},
        "Stock option expense was $50.0 million in 2014.",
        ["A4.1"],
        False,
    ),
    (
        {"r": BY_PRODUCT},
        "Total revenue was $780.0 million in 2014.",
        ["A1.1"],
        False,
    ),
    (
        {"o": OBLIGATIONS},
        "Long-term debt was $1,115.0 million at December 31, 2012.",
        ["A4.1"],
        False,
    ),
    (
        {"s": SEGMENT_COLUMNS},
        "Total net sales were $431.0 million in 2014.",
        ["A1.3"],
        True,
    ),
    (
        {"s": SEGMENT_COLUMNS},
        "Tools net sales were $431.0 million in 2014.",
        ["A1.3"],
        False,
    ),
    (
        {"s": SEGMENT_COLUMNS},
        "Net sales were $280.0 million in 2014.",
        ["A1.1"],
        False,
    ),
    (
        {"p": PAYMENTS},
        "Payments due total $1,040.0 million, of which $80.0 million falls in 2013.",
        ["A3.5", "A3.1"],
        True,
    ),
    (
        {"p": PAYMENTS},
        "Debt payments are $1,040.0 million in total.",
        ["A3.5"],
        False,
    ),
    (
        {"p": PAYMENTS},
        "Lease payments of $140.0 million are due, $25.0 million of them in 2015.",
        ["A2.5", "A2.3"],
        True,
    ),
    (
        {"p": PAYMENTS},
        "Leases are 13.5% of all payments due.",
        ["divide(A2.5, A3.5)"],
        True,
    ),
    (
        {"p": PAYMENTS},
        "Debt is 13.5% of all payments due.",
        ["divide(A2.5, A3.5)"],
        False,
    ),
    (
        {"r": BY_PRODUCT},
        "Freight was 94.5% of total revenue in 2014.",
        ["divide(A1.1, A3.1)"],
        True,
    ),
    (
        {"r": BY_PRODUCT},
        "Other revenue was 5.5% of the total in 2014.",
        ["divide(A2.1, A3.1)"],
        True,
    ),
    (
        {"r": BY_PRODUCT},
        "Freight was 5.5% of total revenue in 2014.",
        ["divide(A2.1, A3.1)"],
        False,
    ),
    # headings that are no segment
    (
        {"p": RETURNS_ACROSS},
        "$100 invested in Marlow at the end of 2010 was worth $138.20 at the end of 2013.",
        ["A1.1", "A1.4"],
        True,
    ),
    (
        {"p": RETURNS_ACROSS},
        "Marlow's total return was 38.2% from 2010 to 2013.",
        [growth("A1.4", "A1.1")],
        True,
    ),
    (
        {"p": RETURNS_ACROSS},
        "The total return on the shares was 38.2% from 2010 to 2013.",
        [growth("A1.4", "A1.1")],
        True,
    ),
    (
        {"p": RETURNS_ACROSS},
        "The peer group returned 38.2% from 2010 to 2013.",
        [growth("A1.4", "A1.1")],
        False,
    ),
    (
        {"r": SWAPS},
        "The interest rate swaps had a fair value of $18.4 million at December 31, 2013.",
        ["A1.2"],
        True,
    ),
    (
        {"r": SWAPS},
        "The swaps carried 2.45% at the end of 2013.",
        ["A1.1"],
        True,
    ),
    (
        {"c": RETURNS_DOWN},
        "An investment in the company was worth $138.2 in 2013.",
        ["A2.1"],
        True,
    ),
    (
        {"c": RETURNS_DOWN},
        "The company's shares returned 38.2% from 2010 to 2013.",
        [growth("A2.1", "A1.1")],
        True,
    ),
    (
        {"c": RETURNS_DOWN},
        "Marlow returned 57.0% from 2010 to 2013.",
        [growth("A2.2", "A1.2")],
        False,
    ),
    (
        {"c": RETURNS_DOWN},
        "The peer group returned 38.2% from 2010 to 2013.",
        [growth("A2.1", "A1.1")],
        False,
    ),
    (
        {"r": SWAPS},
        "Fuel contracts had a fair value of $18.4 million at December 31, 2013.",
        ["A1.2"],
        False,
    ),
    # changes and levels
    (
        {"n": RESULTS},
        "Service revenue rose 6.4% to $209 million in 2014.",
        ["A2.2", "A2.1"],
        True,
    ),
    (
        {"n": RESULTS},
        "Service revenue climbed to $209 million in 2014.",
        ["A2.1"],
        True,
    ),
    (
        {"n": RESULTS},
        "Interest expense saw a 33.2% drop in 2014, to $14.1 million.",
        ["A3.1", "A3.2"],
        True,
    ),
    (
        {"n": RESULTS},
        "Interest expense in 2014 was $14.1 million, a 33.2% drop.",
        ["A3.2", "A3.1"],
        True,
    ),
    (
        {"s": YEARS},
        "Net sales in 2015 were 9.5% above 2013.",
        [growth("A1.5", "A1.3")],
        True,
    ),
    (
        {"s": YEARS},
        "Net sales in 2014 were $18.4 million above 2013.",
        ["subtract(A1.4, A1.3)"],
        True,
    ),
    (
        {"t": LOANS},
        "Loans held have an unrecorded value of $813.0 million.",
        ["subtract(A1.2, A1.1)"],
        True,
    ),
    (
        {"x": LOSSES},
        "The accumulated other comprehensive loss changed by $37.0 million in 2014.",
        ["subtract(A1.1, A1.2)"],
        True,
    ),
    (
        {"x": LOSSES},
        "The accumulated other comprehensive loss moved by $37.0 million in 2014.",
        ["subtract(A1.2, A1.1)"],
        True,
    ),
    (
        {"x": LOSSES},
        "Net income swung by $40.0 million between 2013 and 2014.",
        ["subtract(A2.1, A2.2)"],
        True,
    ),
    (
        {"x": LOSSES},
        "Net income swung by $40.0 million between 2013 and 2014.",
        ["subtract(A2.2, A2.1)"],
        True,
    ),
    (
        {"x": LOSSES},
        "The accumulated other comprehensive loss narrowed by $37.0 million in 2014.",
        ["subtract(A1.1, A1.2)"],
        False,
    ),
    (
        {"n": RESULTS},
        "Service revenue fell 6.4% to $209 million in 2014.",
        ["A2.2", "A2.1"],
        False,
    ),
    (
        {"n": RESULTS},
        "Interest expense rose 33.2% in 2014.",
        ["A3.1"],
        False,
    ),
    (
        {"n": RESULTS},
        "Service revenue was 6.4% of the total in 2014.",
        ["A2.2"],
        False,
    ),
    (
        {"n": RESULTS},
        "Service revenue rose by $209 million in 2014.",
        ["A2.1"],
        False,
    ),
    (
        {"n": RESULTS},
        "Equipment revenue rose 6.4% in 2014.",
        ["A2.2"],
        False,
    ),
    (
        {"s": YEARS},
        "Net sales in 2015 were 9.5% above 2014.",
        [growth("A1.5", "A1.3")],
        False,
    ),
    (
        {"t": LOANS},
        "Loans held have a fair value of $813.0 million.",
        ["subtract(A1.2, A1.1)"],
        False,
    ),
    (
        {"s": YEARS},
        "Net sales were 9.5% below 2013 in 2015.",
        [growth("A1.5", "A1.3")],
        False,
    ),
    (
        {"t": DEFICITS},
        "The pension deficit changed by $142.0 million in 2013.",
        ["subtract(A3.1, A3.2)"],
        True,
    ),
    (
        {"t": DEFICITS},
        "There was a swing of $142.0 million in the pension deficit in 2013.",
        ["subtract(A3.2, A3.1)"],
        True,
    ),
    (
        {"t": DEFICITS},
        "The pension deficit did not change by $142.0 million in 2013.",
        ["subtract(A3.2, A3.1)"],
        False,
    ),
    (
        {"t": DEFICITS},
        "The pension deficit widened by $142.0 million in 2013.",
        ["subtract(A3.1, A3.2)"],
        False,
    ),
    (
        {"n": RESULTS},
        "Service revenue came to $209 million in 2014, an increase of 6.4%.",
        ["A2.1", "A2.2"],
        True,
    ),
    (
        {"n": RESULTS},
        "In 2014, service revenue increased 6.4%, equipment revenue fell 3.1%.",
        ["A2.2", "A4.2"],
        True,
    ),
    (
        {"s": YEARS},
        "Net sales in 2015 stood 37.0% above 2008.",
        [growth("A1.5", "A1.2")],
        True,
    ),
    (
        {"s": YEARS},
        "Operating income saw a 21.0% rise in 2008.",
        [growth("A2.2", "A2.1")],
        True,
    ),
    (
        {"s": YEARS},
        "Operating income saw a 21.0% drop in 2008.",
        [growth("A2.2", "A2.1")],
        False,
    ),
    (
        {"s": YEARS},
        "Net sales were 37.0% below 2008 in 2015.",
        [growth("A1.5", "A1.2")],
        False,
    ),
    (
        {"s": YEARS},
        "Net sales in 2015 stood 37.0% above 2007.",
        [growth("A1.5", "A1.2")],
        False,
    ),
    # neighbouring rows and years
    (
        {"r": RIGS},
        "Active rigs declined from 294 at year-end 2010 to 268 at year-end 2013.",
        ["A1.1", "A1.4"],
        True,
    ),
    (
        {"r": RIGS},
        "Active rigs declined from 294 at year-end 2010 to 280 at year-end 2013.",
        ["A1.1", "A1.3"],
        False,
    ),
    (
        {"c": RETURNED},
        "Marlow returned $4.3 billion to shareholders in 2014, against 2013's $3.6 billion.",
        ["A1.2", "A1.1"],
        True,
    ),
    (
        {"c": RETURNED},
        "Shareholders received $4.3 billion in 2013, against $3.6 billion in 2014.",
        ["A1.2", "A1.1"],
        False,
    ),
    (
        {"a": AWARDS},
        "Restricted units are 62.0% of the total in 2014.",
        ["divide(A2.1, A4.1)"],
        True,
    ),
    (
        {"a": AWARDS},
        "Restricted units are 62.0% of total stock-based compensation in 2014.",
        ["divide(A2.1, A4.1)"],
        True,
    ),
    (
        {"a": AWARDS},
        "Stock options are 62.0% of the total in 2014.",
        ["divide(A2.1, A4.1)"],
        False,
    ),
    (
        {"n": AWARDS_AFTER_TAX},
        "The net-of-tax expense was $32.0 million in 2014.",
        ["A3.1"],
        True,
    ),
    (
        {"n": AWARDS_AFTER_TAX},
        "Stock-based compensation expense, net of tax, was $32.0 million in 2014.",
        ["A3.1"],
        True,
    ),
    (
        {"n": AWARDS_AFTER_TAX},
        "The net-of-tax expense was $50.0 million in 2014.",
        ["A1.1"],
        False,
    ),
    (
        {"n": AWARDS_AFTER_TAX},
        "Total expense was $32.0 million in 2014.",
        ["A3.1"],
        False,
    ),
    (
        {"v": AVERAGES},
        "Commercial loans were $4,310.0 million in 2014.",
        ["A1.1"],
        True,
    ),
    (
        {"v": AVERAGES},
        "Average commercial loans were $4,150.0 million in 2014.",
        ["A2.1"],
        True,
    ),
    (
        {"v": AVERAGES},
        "Commercial loans were $4,150.0 million in 2014.",
        ["A2.1"],
        False,
    ),
    (
        {"v": AVERAGES},
        "Average commercial loans were $4,310.0 million in 2014.",
        ["A1.1"],
        False,
    ),
    (
        {"r": RIGS},
        "Active rigs fell from 294 at the start of 2011 to 268 at the end of 2013.",
        ["A1.1", "A1.4"],
        True,
    ),
    (
        {"r": RIGS},
        "Active rigs fell 8.8% from the start of 2011 to the end of 2013.",
        [growth("A1.4", "A1.1")],
        True,
    ),
    (
        {"r": RIGS},
        "Active rigs fell from 301 at the start of 2011 to 268 at the end of 2013.",
        ["A1.2", "A1.4"],
        False,
    ),
    (
        {"c": RETURNED},
        "The company returned $4.3 billion to shareholders in 2014, against $3.6 billion in 2013.",
        ["A1.2", "A1.1"],
        True,
    ),
    (
        {"c": RETURNED},
        "Capital returned to shareholders was $4.3 billion in 2014, more than in 2013.",
        ["A1.2"],
        True,
    ),
    (
        {"c": RETURNED},
        "Capital returned to shareholders rose 19.4%, to $4.3 billion in 2014 against 2013.",
        [growth("A1.2", "A1.1"), "A1.2"],
        True,
    ),
    (
        {"c": RETURNED},
        "Capital returned to shareholders was $3.6 billion in 2014, less than in 2013.",
        ["A1.1"],
        False,
    ),
    # a mix, written after the rules above to see how well they carry over
    (
        {"c": SPENDING},
        "Spending on vessels was $140.0 million in 2012, 59.1% more than in 2011.",
        ["A1.3", growth("A1.3", "A1.2")],
        True,
    ),
    (
        {"c": SPENDING},
        "Total capital spending rose 54.6% to $201.0 million in 2012.",
        [growth("A3.3", "A3.2"), "A3.3"],
        True,
    ),
    (
        {"c": SPENDING},
        "| # | Statement | Period | Number | Source line |\n"
        "|---|---|---|---|---|\n"
        "| a | Growth in total capital spending | 2010 to 2012 | 34.0% | Total |\n"
        "| b | Vessel spending | 2012 | $140.0 million | Vessels |\n",
        [growth("A3.3", "A3.1"), "A1.3"],
        True,
    ),
    (
        {"s": YEARS},
        "| Metric | 2014 | 2015 | Change |\n"
        "|---|---|---|---|\n"
        "| Net sales | $431.0 million | $452.0 million | 4.9% |\n",
        ["A1.4", "A1.5", growth("A1.5", "A1.4")],
        True,
    ),
    (
        {"m": NO_UNIT_LONG},
        "Net earnings rose 8.1% to $214.0 million, and diluted earnings per share "
        "rose to $1.96 from $1.77.",
        [growth("A2.1", "A2.2"), "A2.1", "A5.1", "A5.2"],
        True,
    ),
    (
        {"v": UNITS},
        "The company granted 450 thousand units in the year at a grant date fair value of $52.20.",
        ["A2.1", "A2.2"],
        True,
    ),
    (
        {"d": DEBTS},
        "Total debt rose 11.1% to $1,000.0 million in 2012.",
        [growth("A3.1", "A3.2"), "A3.1"],
        True,
    ),
    (
        {"d": DEBTS},
        "Senior notes made up 80.0% of total debt in 2012.",
        ["divide(A1.1, A3.1)"],
        True,
    ),
    (
        {"c": SPENDING},
        "Vessels were 69.7% of the 2012 capital program.",
        ["divide(A1.3, A3.3)"],
        True,
    ),
    (
        {"d": DEBTS},
        "The term loan was $1,000.0 million in 2012.",
        ["A3.1"],
        False,
    ),
    (
        {"p": PAYMENTS},
        "Of the total payments, 7.7% fall due in 2013.",
        ["divide(A3.1, A3.5)"],
        True,
    ),
    (
        {"h": HEDGES},
        "Swaps had a notional amount of $400.0 million and a weighted-average rate of 3.4%.",
        ["A1.1", "A1.3"],
        True,
    ),
    (
        {"h": HEDGES},
        "The company held swaps on $400.0 million of debt.",
        ["A1.1"],
        True,
    ),
    (
        {"h": HEDGES},
        "The company held swaps on $150.0 million of debt.",
        ["A2.1"],
        False,
    ),
    (
        {"n": LIQUIDITY},
        "Operating cash flow was $209 million in 2012, 16.1% above 2011.",
        ["A2.1", "A2.3"],
        True,
    ),
    (
        {"n": LIQUIDITY},
        "Receivables fell 12.5% to $70 million at the end of 2012.",
        ["A3.1", "A3.2"],
        True,
    ),
    (
        {"n": LIQUIDITY},
        "Inventories rose by $6 million to $152 million.",
        ["A3.3", "A3.5"],
        True,
    ),
    (
        {"n": LIQUIDITY},
        "Inventories fell by $6 million to $152 million.",
        ["A3.3", "A3.5"],
        False,
    ),
    (
        {"t": TAX_BENEFITS},
        "Unrecognized tax benefits rose from $33.0 million at the start of 2012 to "
        "$35.0 million at the end of the year.",
        ["A1.1", "A4.1"],
        True,
    ),
    (
        {"d": DEBTS},
        "The change in total debt in 2012 was $100.0 million.",
        ["subtract(A3.1, A3.2)"],
        True,
    ),
    (
        {"d": DEBTS},
        "Long-term debt was $950.0 million in 2012.",
        ["A5.1"],
        True,
    ),
    (
        {"d": DEBTS},
        "Total debt was $950.0 million in 2012.",
        ["A5.1"],
        False,
    ),
    (
        {"d": DEBTS},
        "Debt stood at $1.0 billion at the end of 2012, up from $900.0 million.",
        ["A3.1", "A3.2"],
        True,
    ),
    (
        {"d": DEBTS},
        "The term loan accounted for 20.0% of debt, against 27.8% in 2011.",
        ["divide(A2.1, A3.1)", "divide(A2.2, A3.2)"],
        True,
    ),
    (
        {"c": SPENDING},
        "Terminal spending more than doubled from $30.0 million in 2010 to $61.0 million in 2012.",
        ["A2.1", "A2.3"],
        True,
    ),
]
