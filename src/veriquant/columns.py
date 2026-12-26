"""The columns of a management report: Actual, Budget, Variance, Last year, Year to date.

They say which version of a figure this is, not which part of the business. So a memo need not
repeat "Actual", but it must say "budget", "variance" or "year to date" where the figure is one.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from veriquant.source import Cell, Place


class Version(StrEnum):
    ACTUAL = "actual"
    PLAN = "budget or forecast"
    BEFORE = "last year"
    VARIANCE = "variance"


_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?"
_YEAR_TO_DATE = re.compile(
    r"\b(?:f?ytd|(?:fiscal )?year[- ]to[- ]date|cumulative|cum\.?|so far this year"
    r"|(?:\w+|\d+) months to)\b",
    re.I,
)
_VERSIONS = {
    Version.VARIANCE: r"var(?:iances?)?\b\.?|diff(?:erences?)?\b\.?|\+/-"
    r"|better\s*/\s*\(?worse\)?|over\s*/\s*\(?under\)?"
    r"|fav\w*\s*/\s*\(?\s*(?:adv|unfav)\w*\)?|(?:\bv|\bvs\.?|\bversus)(?=\s|$)|\u0394|\bdelta\b",
    Version.PLAN: r"budget(?:ed)?\b|\bbud\b|\bplan(?:ned)?\b|\btarget\b|forecast\b|\bfcst\b"
    r"|\boutlook\b|\blatest estimate\b",
    Version.BEFORE: r"\b(?:last|prior|previous) (?:year|yr)\b|\b[lp]y\b",
    Version.ACTUAL: r"\bactuals?\b|\bact\b",
}
_PERIOD_WORDS = re.compile(
    rf"\b{_MONTH}(?=\W|\d|$)|\b(?:fy\s?\d*|q[1-4]|h[12])\b|\b(?:month|period|year|quarter|full|to|the|and"
    r"|ended|as|at|of)\b|\b\d{1,4}(?:st|nd|rd|th)?\b|[%£$€'\"()/.,:&+-]|\b(?:gbp|usd|eur)\b",
    re.I,
)


@dataclass(frozen=True)
class Column:
    version: Version | None
    year_to_date: bool
    period: str  # the heading without its version, to find the columns that belong together
    part: str  # what is left and may name a part of the business: "Europe"


def read_column(heading: str) -> Column:
    text = " ".join(heading.split())
    year_to_date = _YEAR_TO_DATE.search(text) is not None
    rest = _YEAR_TO_DATE.sub(" ", text)
    found = [version for version, words in _VERSIONS.items() if re.search(words, rest, re.I)]
    for words in _VERSIONS.values():
        rest = re.sub(words, " ", rest, flags=re.I)
    period = " ".join(re.sub(r"[%()£$€]", " ", rest).split()).casefold()
    part = " ".join(_PERIOD_WORDS.sub(" ", rest).split())
    return Column(found[0] if found else None, year_to_date, period, part)


def is_report(place: Place) -> bool:
    """Whether its table compares versions of the same figures."""
    versions = {read_column(heading).version for heading in place.headings}
    return len(versions) > 1 and bool(
        versions & {Version.PLAN, Version.BEFORE} or versions >= {Version.ACTUAL, Version.VARIANCE}
    )


def without_year_to_date(text: str) -> str:
    return _YEAR_TO_DATE.sub(" ", text)


def says_year_to_date(text: str) -> bool:
    return _YEAR_TO_DATE.search(text) is not None


# --- costs --------------------------------------------------------------------

_SPENDING = re.compile(
    r"\b(?:overheads?|payroll|wages|salar(?:y|ies)|labou?r|marketing|rent|ingredients|packaging"
    r"|materials|utilities|suppliers?|administration|hosting|capex|capital (?:spend|expenditure)"
    r"|travel|insurance|software|fees)\b",
    re.I,
)
_RESULT = re.compile(
    r"\b(?:income|profits?|earnings|ebitda?|results?|margins?|surplus|returns?|revenues?|sales"
    r"|cash|net|movement|change|balance|equity|received)\b",
    re.I,
)
_COSTS_IN_BRACKETS = re.compile(
    r"\b(?:costs?|expenses?|outflows?)\s+(?:are\s+)?(?:shown\s+)?(?:in brackets|in parenthes[ei]s"
    r"|as negatives?|negative)\b",
    re.I,
)


def is_cost_below_zero(place: Place) -> bool:
    """Whether a table shows a cost as a negative number: "Marketing (226)" costs 226.

    Its name or a line above the table has to say that it is a cost, and no other column may show
    it as positive.
    """
    if place.table is None or _RESULT.search(place.name):
        return False
    if not _SPENDING.search(place.name) and not _COSTS_IN_BRACKETS.search(place.title):
        return False
    versions = {Version.ACTUAL, Version.PLAN, Version.BEFORE, None}
    row = [
        cell.value
        for heading, cell in _row(place)
        if cell.value and read_column(heading).version in versions
    ]
    return bool(row) and all(value < 0 for value in row)


def _row(place: Place) -> list[tuple[str, Cell]]:
    assert place.table is not None
    return list(zip(place.headings, place.table.rows[place.row - 1].cells, strict=False))


# --- which way a variance goes ------------------------------------------------

_SHORT = r"behind|below|short(?: of|fall)?|miss(?:ed|es)?|lower|less|under|down|light"
_AHEAD = r"ahead|above|beat|beats|exceed(?:ed|s|ing)?|higher|more|over|up|outperformed"
_SPENT_MORE = re.compile(r"\bover-?\s?(?:spen[dt]|r[au]n)(?:ing|s)?\b", re.I)
_SPENT_LESS = re.compile(r"\bunder-?\s?spen[dt](?:ing|s)?\b", re.I)
_WAYS = re.compile(rf"\b(?:(?P<short>{_SHORT})|(?P<ahead>{_AHEAD}))\b", re.I)
_GOOD = re.compile(r"\b(?:favou?rable|better)\b", re.I)
_BAD = re.compile(r"\b(?:adverse|unfavou?rable|worse)\b", re.I)
# "Fav / (Adv)" and "favorable / (unfavorable)" say that a positive variance is good.
_GOOD_IS_POSITIVE = re.compile(
    r"\bfav\w*\s*/\s*\(?\s*(?:adv|unfav)|\bbetter\s*/\s*\(?\s*worse", re.I
)
_VARIES = re.compile(
    rf"\b(?:variances?|var|difference|against|versus|vs|than|{_SHORT}|{_AHEAD})\b", re.I
)


def says_variance(text: str) -> bool:
    words = (_SPENT_MORE, _SPENT_LESS, _VARIES, _GOOD, _BAD)
    return any(pattern.search(text) for pattern in words)


def _beside(place: Place) -> tuple[Decimal, Decimal] | None:
    """The figure and the budget that a variance was worked out from, out of the same row.

    They are the only two that give this variance, as an amount or a percentage.
    """
    if place.table is None or place.cell.value is None:
        return None
    mine = read_column(place.heading)
    size, step = abs(place.cell.value), Decimal(1).scaleb(-place.cell.decimals)
    figures: list[tuple[Column, Decimal]] = [
        (column, cell.value)
        for heading, cell in _row(place)
        if cell.value is not None
        and (column := read_column(heading)).part == mine.part
        and column.year_to_date == mine.year_to_date
    ]
    against_plan = [value for column, value in figures if column.version is Version.PLAN]
    actuals = [value for column, value in figures if column.version in (Version.ACTUAL, None)]
    found = set()
    for actual in actuals:
        for plan in against_plan:
            gap = abs(actual - plan)
            percent = gap / abs(plan) * 100 if plan else None
            if abs(gap - size) <= step or (percent is not None and abs(percent - size) <= step):
                found.add((actual, plan))
    return found.pop() if len(found) == 1 else None


def way_of_variance(claim: str, place: Place) -> tuple[bool | None, str]:
    """Whether the memo gives the direction of a variance rightly, or None with the reason.

    A minus can mean "less than planned" or "bad for profit", so the sign of the variance itself
    does not settle it. The two figures it was worked out from do.
    """
    if _GOOD_IS_POSITIVE.search(f"{place.heading} {place.title}") and place.cell.value:
        good, bad = _GOOD.search(claim), _BAD.search(claim)
        if bool(good) != bool(bad) and not _WAYS.search(claim):
            right = (place.cell.value > 0) is bool(good)
            return right, "the source marks it as " + ("adverse." if good else "favorable.")
    both = _beside(place)
    if both is None:
        return None, "code cannot find the two figures that it was worked out from."
    return way_between(
        claim, *both, is_cost_below_zero(place), _RESULT.search(place.name) is not None
    )


def way_between(
    claim: str, actual: Decimal, plan: Decimal, is_cost: bool, is_result: bool
) -> tuple[bool | None, str]:
    """Whether "ahead of" or "under" budget fits a figure and its budget."""
    more, less = _SPENT_MORE.search(claim), _SPENT_LESS.search(claim)
    ways = {match.lastgroup for match in _WAYS.finditer(claim)}
    if not more and not less and len(ways) != 1:
        return None, "the memo does not clearly say which way it went."
    shown = f"the source has {actual:,} against {plan:,}."
    if more or less or is_cost:
        if actual * plan < 0:
            return None, "one of the two figures is negative, so it is unclear which way is up."
        actual, plan = abs(actual), abs(plan)
    elif (actual < 0 or plan < 0) and not is_result:
        return None, "a figure is negative, so it is unclear which way is up."
    above = bool(more) or (not less and "ahead" in ways)
    if actual == plan:
        return False, "the two figures are equal."
    return (actual > plan) is above, shown
