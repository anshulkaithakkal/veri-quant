"""Which period a text names: "Q3 2024", "the second half", "Three months ended June 30, 2024".

A year alone is `source.years_in`. This is about the rest: how long a period is, and where in the
year it ends.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from veriquant.calculate import Result
from veriquant.source import Place, years_in

_MONTH_NAMES = (
    r"\b(?:(Jan)(?:uary)?|(Feb)(?:ruary)?|(Mar)(?:ch)?|(Apr)(?:il)?|(May)|(June?)|(July?)"
    r"|(Aug)(?:ust)?|(Sept?)(?:ember)?|(Oct)(?:ober)?|(Nov)(?:ember)?|(Dec)(?:ember)?)\b"
)
_MONTH = re.compile(rf"{_MONTH_NAMES}|{_MONTH_NAMES.upper().replace(chr(92) + 'B', chr(92) + 'b')}")
_ISO = re.compile(r"\b(?:19|20)\d\d-(\d\d)(?:-\d\d)?\b")
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}
_ORDINALS |= {"fourth": 4, "4th": 4, "final": 4, "last": 4}
_QUARTER = re.compile(
    r"(?<![\w-])(?:(?:q|quarter )([1-4])|([1-4])q)(?![1-9]?[a-z])"
    r"|\b(first|second|third|fourth|1st|2nd|3rd|4th|final)[- ](?:fiscal[- ])?quarter\b",
    re.I,
)
_HALF = re.compile(
    r"(?<![\w-])(?:h([12])|([12])h)(?![1-9]?[a-z])|\b(first|second|1st|2nd)[- ]half\b", re.I
)
_LENGTHS = {
    3: r"three[- ]months?|3[- ]months?|quarter(?:ly|s)?(?! of (?!fiscal|(?:19|20)\d\d))",
    6: r"six[- ]months?|6[- ]months?|half[- ]year(?:ly)?",
    9: r"nine[- ]months?|9[- ]months?",
    12: r"years? end(?:ed|ing)|twelve[- ]months?|12[- ]months?|full[- ]year|annual(?:ly)?"
    r"|for the year(?! to date)",
}
_FISCAL_YEAR = re.compile(r"(?<![\w-])(?:fy ?'?\d*|fiscal(?: year)? (?:19|20)\d\d)(?![\w-])", re.I)
_A_FRACTION = re.compile(r"\b(?:a|one|three|nearly|about|almost)[ -]quarters?\s+of\b", re.I)


@dataclass(frozen=True)
class Period:
    months: frozenset[int] = frozenset()  # how long: 3, 6, 9 or 12
    quarters: frozenset[int] = frozenset()  # 1 to 4
    halves: frozenset[int] = frozenset()  # 1 or 2
    ends: frozenset[int] = frozenset()  # the months it names, 1 to 12
    fiscal: bool = False

    @property
    def is_known(self) -> bool:
        return bool(self.months or self.quarters or self.halves or self.ends)

    @property
    def is_short(self) -> bool:
        """Clearly less than a year."""
        return bool(self.quarters or self.halves or self.months - {12}) and 12 not in self.months

    @property
    def last_month(self) -> int | None:
        """Where in the year it ends, if it names one place."""
        # "Quarter 3 (July to September)" names two months and one quarter.
        ways = (self.ends, {q * 3 for q in self.quarters}, {h * 6 for h in self.halves})
        return next((next(iter(ends)) for ends in ways if len(ends) == 1), None)


_BASE_YEAR = re.compile(
    r"\b(?:from|over|versus|vs\.?|than|above|below|on|compared (?:with|to)|against)\s+(?:in\s+)?"
    r"(?:fiscal\s+)?(?:19|20)\d\d\b",
    re.I,
)


_PART = (
    r"(?:the\s+)?(?:end\s+of\s+|end-)?(?:the\s+)?"
    r"(?:Q[1-4]|[1-4]Q|(?:first|second|third|fourth) quarter"
    r"|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?"
    r"|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b(?!\s*\d{1,2}\b)"
    r"(?:\s+(?:of\s+)?(?:(?:19|20)\d\d|last year|(?:a|the) year (?:earlier|before|ago)))?"
)
_BASE_PART = re.compile(
    r"\b(?:than|versus|vs\.?|behind|ahead of|up on|down on|since|compared (?:with|to)|against"
    r"|after|following|into|until"
    r"|(?:up|down|higher|lower|(?:up|down) \S*\d\S*) from|\d%? (?:above|below|over|on))"
    rf"\s+(?:in\s+)?{_PART}",
    re.I,
)


def without_base_part(text: str) -> str:
    """Leave out the month or quarter that a change is measured from: "9.1% behind Q3 2025"."""
    return _BASE_PART.sub(" ", text)


def without_base(text: str) -> str:
    """Leave out the year that a change is measured from: "up 6.4% from 2013" is not about 2013.

    "from $14 million in 2013" is.
    """
    return _BASE_YEAR.sub(" ", text)


def period_in(text: str) -> Period:
    text = _A_FRACTION.sub(" ", text)
    quarters = {int(m[1] or m[2] or _ORDINALS[m[3].lower()]) for m in _QUARTER.finditer(text)}
    halves = {int(m[1] or m[2] or _ORDINALS[m[3].lower()]) for m in _HALF.finditer(text)}
    ends = {(m.lastindex - 1) % 12 + 1 for m in _MONTH.finditer(text) if m.lastindex}
    ends |= {int(m[1]) for m in _ISO.finditer(text) if 1 <= int(m[1]) <= 12}
    lengths = {
        months
        for months, words in _LENGTHS.items()
        if re.search(rf"(?<![\w-])(?:{words})(?![\w-])", text, re.I)
    }
    # "the third quarter": the word "quarter" itself adds nothing.
    if quarters or halves:
        lengths -= {3, 6}
        lengths |= {3} if quarters else {6}
    if not lengths and _FISCAL_YEAR.search(text):
        lengths = {12}  # but "the first quarter of fiscal 2024" is a quarter
    return Period(
        frozenset(lengths),
        frozenset(quarters),
        frozenset(halves),
        frozenset(ends),
        re.search(r"\bfiscal|\bFY", text) is not None,
    )


def differ(memo: Period, source: Period) -> bool:
    """Whether two texts cannot mean the same part of a year. Lengths are compared elsewhere."""
    if memo.quarters and source.quarters:
        return not memo.quarters & source.quarters
    if memo.halves and source.halves:
        return not memo.halves & source.halves
    if memo.ends and source.ends:
        # The 1st of January is the 31st of December.
        near = {12 if month == 1 else month - 1 for month in memo.ends if month == 1}
        near |= {1} if 12 in memo.ends else set()
        return not (memo.ends | near) & source.ends
    if memo.fiscal or source.fiscal:
        return False  # the third quarter of a fiscal year may end in any month
    for one, other in ((memo, source), (source, memo)):
        named = {q * 3 for q in one.quarters} or {h * 6 for h in one.halves}
        if named and other.ends:
            return not named & other.ends
    return False


def of_place(place: Place) -> Period:
    """The period of a figure in a source: its heading, or its row, or the title of its table."""
    texts = (place.name, place.quote) if place.prose else (place.heading, place.name, place.title)
    if not place.prose and re.search(r"\bf?ytd\b|\byear[- ]to[- ]date\b", place.heading, re.I):
        texts = texts[:2]  # the title may say "Quarter 3"
    return next((found for text in texts if (found := period_in(text)).is_known), Period())


_YEAR_BEFORE = re.compile(
    r"\b(?:(?:a|one) year (?:earlier|ago|before)|(?:the )?(?:year (?:before|earlier)"
    r"|(?:previous|prior|preceding) (?:fiscal )?year)|year-ago|year-earlier)\b",
    re.I,
)
_YEARS_BEFORE = re.compile(r"\b(two|three|four|five) years (?:earlier|ago|before)\b", re.I)


def years_back(text: str) -> int | None:
    """1 for "a year earlier", or None if the text does not say so."""
    if _YEAR_BEFORE.search(text):
        return 1
    if match := _YEARS_BEFORE.search(text):
        return ("two", "three", "four", "five").index(match[1].lower()) + 2
    return None


def when(place: Place) -> tuple[int, int] | None:
    """The year and month in which the period of a figure ends."""
    texts = (place.name, place.quote) if place.prose else (place.heading, place.name, place.title)
    if place.prose:
        texts = tuple(map(without_base, texts))
    years = next((found for text in texts if (found := years_in(text))), set())
    if len(years) != 1:
        return None
    year = next(iter(years))
    if place.prose and (back := years_back(place.name)) and not years_in(place.name):
        year -= back
    return year, of_place(place).last_month or 12


def of_result(result: Result) -> list[Period]:
    """The periods of a calculation. Quarters that are added up make a longer one."""
    found = [of_place(place) for place in result.places]
    quarters = [period.quarters for period in found]
    rows = {(place.source, place.section, place.name) for place in result.places}
    added = result.term.addends == len(found) > 1 and len(rows) == 1
    if not added or not all(len(each) == 1 for each in quarters):
        return found
    together: frozenset[int] = frozenset().union(*quarters)
    half = {frozenset({1, 2}): 1, frozenset({3, 4}): 2}.get(together)
    return [Period(frozenset({3 * len(together)}), halves=frozenset({half} if half else ()))]


def covers_whole_year(result: Result) -> bool:
    """Whether a calculation adds up the four quarters, or the two halves, of one row."""
    periods = [of_place(place) for place in result.places]
    quarters: set[int] = set().union(*(period.quarters for period in periods))
    halves: set[int] = set().union(*(period.halves for period in periods))
    added = result.term.addends == len(result.places)
    return added and (len(quarters) == 4 or len(halves) == 2)


def is_part_of_year(place: Place) -> str:
    """Why a column does not cover the year it names, or ""."""
    period = of_place(place)
    if period.is_short:
        what = {3: "a quarter", 6: "six months", 9: "nine months"}
        return what.get(min(period.months, default=3), "a part of the year")
    if not period.ends or 12 in period.months or place.prose:
        return ""
    same = [heading for heading in _siblings(place) if years_in(heading) == _years(place)]
    months = {month for heading in same for month in period_in(heading).ends}
    if len(months) > 2:
        return "one month"
    return "an earlier date in that year" if months and max(months) > max(period.ends) else ""


def _years(place: Place) -> set[int]:
    return years_in(place.heading) or years_in(place.name)


def _siblings(place: Place) -> Sequence[str]:
    return place.headings if period_in(place.heading).is_known else place.rows
