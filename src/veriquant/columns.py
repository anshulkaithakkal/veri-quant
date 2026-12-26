"""The columns of a management report: Actual, Budget, Variance, Last year, Year to date.

They say which version of a figure this is, not which part of the business. So a memo need not
repeat "Actual", but it must say "budget", "variance" or "year to date" where the figure is one.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from veriquant.source import Cell, Place, Source, years_in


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
    r"|ended|as|at|of|date)\b|\b\d{1,4}(?:st|nd|rd|th)?\b|[%£$€'\"()/.,:&+-]|\b(?:gbp|usd|eur)\b",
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


_WHOLE = frozenset({"", "total", "overall", "combined", "group", "consolidated"})


def _same_part(one: str, other: str) -> bool:
    """ "Difference to budget" belongs to "Total 2026", next to "Restricted"."""
    one, other = one.casefold(), other.casefold()
    return one == other or (one in _WHOLE and other in _WHOLE)


def is_plan_table(place: Place) -> bool:
    """Whether a whole table is the plan: "Oct plan by site", with columns for the sites."""
    if place.prose or any(read_column(heading).version for heading in place.headings):
        return False
    versions = {
        version
        for version in (Version.PLAN, Version.ACTUAL, Version.VARIANCE)
        if re.search(_VERSIONS[version], f"{place.source.replace('_', ' ')} {place.title}", re.I)
    }
    return versions == {Version.PLAN}


def same_figure(one: Place, other: Place) -> bool:
    """Whether two tables with the same rows and columns have these in the same place."""
    return (
        one.source != other.source
        and not (one.prose or other.prose)
        and bool(one.name)
        and (one.name, one.section, one.heading) == (other.name, other.section, other.heading)
    )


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
    if place.table is None or (_RESULT.search(place.name) and not _COST_TOTAL.search(place.name)):
        return False
    named = _SPENDING.search(place.name) or _COSTS_IN_BRACKETS.search(place.title)
    if not named and not _adds_up_to_costs(place):
        return False
    versions = {Version.ACTUAL, Version.PLAN, Version.BEFORE, None}
    row = [
        cell.value
        for heading, cell in _row(place)
        if cell.value and read_column(heading).version in versions
    ]
    return bool(row) and all(value < 0 for value in row)


_COST_TOTAL = re.compile(
    r"^\W*(?:total|all)\s+(?:\w+\s+){0,2}(?:costs?|expenses?|expenditures?|spend(?:ing)?|outgoings)\W*$",
    re.I,
)


def _adds_up_to_costs(place: Place) -> bool:
    """Whether it is in a negative row of a sum called "Total expenditure", or in that sum.

    A variance has its own signs, so the columns with the figures themselves decide.
    """
    assert place.table is not None
    rows = place.table.rows
    return any(
        read_column(heading).version is not Version.VARIANCE
        and all(len(row.cells) > index for row in rows)
        and _is_part_of_costs(place.row - 1, [row.cells[index] for row in rows], place.table)
        for index, heading in enumerate(place.headings)
    )


def _is_part_of_costs(row: int, column: list[Cell], table: Source) -> bool:
    for total in range(row, len(column)):
        value = column[total].value
        if value is None or value > 0:
            return False
        if _COST_TOTAL.search(table.rows[total].account or table.rows[total].name):
            break
    else:
        return False
    added, step = Decimal(0), Decimal(1).scaleb(-column[total].decimals)
    for first in range(total - 1, -1, -1):
        part = column[first].value
        if part is None or part > 0:
            return False
        added += part
        if first <= row and abs(added - value) <= step * (total - first + 1) / 2:
            return True
    return False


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
# "Fav / (Adv)" and "positive is favourable" say that a positive variance is good.
_GOOD_IS_POSITIVE = re.compile(
    r"\bfav\w*\s*/\s*\(?\s*(?:adv|unfav)|\bbetter\s*/\s*\(?\s*worse"
    r"|\bpositive\s+(?:variances?\s+)?(?:is|are|means?|=)\s+(?:fav|better|good)"
    r"|(?<!un)\bfavou?rable\s+(?:is\s+|variances?\s+(?:are\s+)?)?(?:=\s*)?positive\b",
    re.I,
)
_LAST_YEAR = re.compile(r"\b(?:last|prior|previous)\s+(?:year|yr)\b|\b[lp]y\b", re.I)
_VARIES = re.compile(
    rf"\b(?:variances?|var|difference|against|versus|vs|than|{_SHORT}|{_AHEAD})\b", re.I
)


def says_variance(text: str) -> bool:
    words = (_SPENT_MORE, _SPENT_LESS, _VARIES, _GOOD, _BAD)
    return any(pattern.search(text) for pattern in words)


_CHANGES = re.compile(r"\b(?:change|movement|increase|decrease|against|on|from|in)\b", re.I)


def _beside(place: Place) -> tuple[Decimal, Decimal] | None:
    """The figure and the budget, or last year's, that a variance was worked out from.

    They are the only two in its row that give this variance, as an amount or a percentage.
    """
    if place.table is None or place.cell.value is None:
        return None
    mine = read_column(place.heading)
    part = " ".join(_CHANGES.sub(" ", mine.part).split())
    size, step = abs(place.cell.value), Decimal(1).scaleb(-place.cell.decimals)
    figures: list[tuple[Column, Decimal]] = [
        (column, cell.value)
        for heading, cell in _row(place)
        if cell.value is not None
        and _same_part((column := read_column(heading)).part, part)
        and column.year_to_date == mine.year_to_date
    ]
    found = set()
    for column, actual in figures:
        if column.version not in (Version.ACTUAL, None):
            continue
        for other, plan in figures:
            if _LAST_YEAR.search(place.heading):
                if not _is_year_before(other, column):
                    continue
            elif other.version is not Version.PLAN:
                continue
            gap = abs(actual - plan)
            percent = gap / abs(plan) * 100 if plan else None
            if abs(gap - size) <= step or (percent is not None and abs(percent - size) <= step):
                found.add((actual, plan))
    return found.pop() if len(found) == 1 else None


def _is_year_before(earlier: Column, later: Column) -> bool:
    if earlier.version is Version.BEFORE:
        return True
    years = years_in(earlier.period), years_in(later.period)
    if earlier.version not in (Version.ACTUAL, None) or not all(len(each) == 1 for each in years):
        return False
    return years[0].pop() + 1 == years[1].pop()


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
