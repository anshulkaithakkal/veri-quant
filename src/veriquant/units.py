"""Units of money and measure, as tables and memos write them.

Everything here reads text a person typed, so a unit that is not stated clearly is
reported as not stated. The caller must then say "can't prove" instead of guessing.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

SCALES = {
    "ones": 1,
    "thousands": 10**3,
    "millions": 10**6,
    "billions": 10**9,
    "trillions": 10**12,
}
SCALE_NAMES = {factor: name for name, factor in SCALES.items()}


class Kind(StrEnum):
    AMOUNT = "amount"  # money or anything counted in thousands or millions
    COUNT = "count"  # people, stores: a table's "USD in millions" does not cover them
    PER_SHARE = "per_share"
    PERCENT = "percent"
    PERCENT_UNSTATED = "percent_unstated"  # "margin" without a % sign: 40.0 or 0.40?
    POINTS = "points"  # percentage points
    RATIO = "ratio"
    YEARS = "years"
    QUARTERS = "quarters"
    MONTHS = "months"
    WEEKS = "weeks"
    DAYS = "days"
    HOURS = "hours"
    MINUTES = "minutes"


TIME_KINDS = frozenset(
    {Kind.YEARS, Kind.QUARTERS, Kind.MONTHS, Kind.WEEKS, Kind.DAYS, Kind.HOURS, Kind.MINUTES}
)
TIME_WORD = r"(?:years?|yrs?|quarters?|months?|weeks?|days?|hours?|minutes?)"


# How many of the last one, for kinds that convert exactly. A month has no fixed number of days.
_IN_MONTHS = {Kind.YEARS: 12, Kind.QUARTERS: 3, Kind.MONTHS: 1}
_IN_MINUTES = {Kind.WEEKS: 10080, Kind.DAYS: 1440, Kind.HOURS: 60, Kind.MINUTES: 1}


def time_factor(source: Kind, wanted: Kind) -> Decimal | None:
    """What turns a length of time into another kind: 12 for years into months."""
    for sizes in (_IN_MONTHS, _IN_MINUTES):
        if source in sizes and wanted in sizes:
            return Decimal(sizes[source]) / sizes[wanted]
    return None


def time_kind(word: str) -> Kind:
    """The kind for "years", "yr" or "day"."""
    return Kind(word.lower().rstrip("s").replace("yr", "year") + "s")


PERCENT_KINDS = frozenset({Kind.PERCENT, Kind.PERCENT_UNSTATED})


@dataclass(frozen=True)
class Unit:
    kind: Kind = Kind.AMOUNT
    currency: str | None = None
    scale: int | None = None  # None means that nothing states it
    text: str = ""  # as written, for the report


# --- currencies ---------------------------------------------------------------

_SYMBOLS = {
    "US$": "USD",
    "C$": "CAD",
    "CA$": "CAD",
    "A$": "AUD",
    "HK$": "HKD",
    "S$": "SGD",
    "NZ$": "NZD",
    "$": "$",  # some dollar; which one is not stated
    "€": "EUR",
    "£": "GBP",
    "¥": "¥",  # yen or yuan
    "₹": "INR",
}
_CODES = (
    "USD|EUR|GBP|JPY|CNY|RMB|INR|CHF|CAD|AUD|NZD|HKD|SGD"
    "|SEK|NOK|DKK|PLN|CZK|HUF|BRL|MXN|ZAR|KRW|TWD"
)
_DOLLARS = frozenset({"USD", "CAD", "AUD", "HKD", "SGD", "NZD"})
_FAMILIES = {"$": _DOLLARS, "¥": frozenset({"JPY", "CNY", "RMB"})}

# Longest first, so that "US$" is not read as "$".
CURRENCY = "|".join(
    [re.escape(symbol) for symbol in sorted(_SYMBOLS, key=len, reverse=True)]
    + [rf"\b(?:{_CODES})(?![A-Za-z])"]
)
_CURRENCY = re.compile(CURRENCY)


def currency_code(text: str) -> str:
    return _SYMBOLS.get(text, text)


def currency_in(text: str) -> str | None:
    """The one currency a label names, or None if it names none or several."""
    found = {currency_code(match[0]) for match in _CURRENCY.finditer(text)}
    if len(found) == 2 and "$" in found and found - {"$"} <= _DOLLARS:
        found.discard("$")  # "$ in millions (USD)"
    return found.pop() if len(found) == 1 else None


def same_currency(first: str | None, second: str | None) -> bool:
    """False only if both are stated and cannot be the same money."""
    if first is None or second is None or first == second:
        return True
    return second in _FAMILIES.get(first, ()) or first in _FAMILIES.get(second, ())


def money(text: str, currency: str | None) -> str:
    """Put a currency in front of a number: "$52.6", "CHF 52.6"."""
    signs = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "$": "$", "¥": "¥", None: ""}
    return signs[currency] + text if currency in signs else f"{currency} {text}"


# --- scales -------------------------------------------------------------------

_SCALE_WORDS = {
    "thousands": r"thousands?|k|'?000'?s?",
    "millions": r"millions?|mn|mm|mio|m",
    "billions": r"billions?|bn|b",
    "trillions": r"trillions?|tn|trn",
}
# Written out, a scale counts anywhere in a label. Short forms are too easily something
# else ("Class B", "m"), so they need a currency in front or brackets around them.
_SCALE_LONG = {
    name: re.compile(rf"(?<!\d)(?<!\d[ -])\b{name[:-1]}s?\b", re.I) for name in _SCALE_WORDS
}
_SCALE_SHORT = {
    name: re.compile(
        rf"(?:{CURRENCY})\s?(?:in\s)?(?:{words})(?![\w'&])"
        # "(b)" and "(m)" on their own are footnote marks far more often than units.
        rf"|(?:\((?:in\s)?|\bin\s)(?!.\W)(?:{words})(?![\w'&])",
        re.I,
    )
    for name, words in _SCALE_WORDS.items()
}


def scale_in(text: str) -> int | None:
    """The one scale a label states, or None if it states none or several.

    A figure inside a label ("customers over $1 million") is not a unit.
    """
    found = {
        name
        for name in _SCALE_WORDS
        if _SCALE_LONG[name].search(text) or _SCALE_SHORT[name].search(text)
    }
    return SCALES[found.pop()] if len(found) == 1 else None


# "Price ($/t)", "Cost (GBP per visit)": money for one of something, whatever the table is in.
_RATE = re.compile(rf"(?:^|\()\s*(?:{CURRENCY})\s?(?:/|per\s)\s?[a-z][\w .-]*(?:\)|$)", re.I)


def is_rate(label: str) -> bool:
    return _RATE.search(label) is not None


_BARE_CURRENCY = re.compile(rf"\(\s*(?:{CURRENCY})\s*\)")


def names_only_currency(title: str) -> bool:
    """Whether a title gives its unit as "(GBP)", which says pounds and not thousands of them."""
    return _BARE_CURRENCY.search(title) is not None and scale_in(title) is None


_IN_FULL = {"euro": "EUR", "pound": "GBP", "dollar": "$"}
_UNIT_OF_LINE = re.compile(
    rf"\(([^()]*)\)|\bin\s((?:{CURRENCY})?[^,.;:()]*)|((?:{CURRENCY})\s?'?000'?s?)\b", re.I
)


def unit_of_line(line: str) -> tuple[int | None, str | None]:
    """The scale and currency that a line above a table gives for it: "EBITDA in $000:".

    None for each that it does not give, or if it gives several.
    """
    scales, currencies = set(), set()
    for match in _UNIT_OF_LINE.finditer(line):
        piece = next(part for part in match.groups() if part is not None).strip()
        in_full = re.fullmatch(r"(?:full |whole )?(euro|pound|dollar)s?", piece, re.I)
        if in_full and match[2]:
            scales.add(1)
            currencies.add(_IN_FULL[in_full[1].lower()])
        elif scale := scale_in(f"({piece})"):
            scales.add(scale)
            currencies |= {currency} if (currency := currency_in(piece)) else set()
    if len(scales) != 1 or len(currencies) > 1:
        return None, None
    return scales.pop(), currencies.pop() if currencies else None


# --- kinds --------------------------------------------------------------------

_PER_SHARE = re.compile(r"\bper\s(?:\w+\s){0,3}(?:share|unit|ads|adr)\b|\beps\b|\bdps\b", re.I)
# Prices of one share. An "average selling price" may well be in thousands.
_SHARE_PRICE = re.compile(
    r"\b(?:stock|share|market|exercise|option|closing|conversion)\s+(?:\w+\s+)?prices?\b", re.I
)
_POINTS = re.compile(r"\b(?:percentage points?|basis points?|bps|ppts?|pp)\b", re.I)
_PERCENT = re.compile(r"%|\bper\s?cent(?:age)?\b|\bpct\b", re.I)
_PERCENT_LIKE = re.compile(r"\b(?:margin|rate|yield|growth|roe|roa|roi|roce|roic)$", re.I)
_RATIO = re.compile(r"\bratio\b|\(x\)|\(times\)|\bmultiple$", re.I)
_COUNT = re.compile(
    r"(?:(?:total|average|number of|no\. of|full-?time|active|new|open|period-?end|closing)\s)*"
    r"(?:head-?count|employees|staff|ftes?|people|stores|shops|branches|sites|locations|customers"
    r"|subscribers|members|users|clients|patients|vehicles|properties)",
    re.I,
)


# "Average maturity (years)", "Days sales outstanding". Not "Three months ended June 30".
_TIME_LABEL = re.compile(
    rf"\((?:in\s)?({TIME_WORD})\)|\bin\s(years|months|weeks|days)\s*$"
    r"|^\s*(days|weeks|months|years)\s(?:sales|payables?|inventor\w+|receivables?|of|outstanding|cash)\b",
    re.I,
)


def kind_in(label: str) -> Kind | None:
    """What a row name or heading says it measures, or None if it does not say."""
    if time := _TIME_LABEL.search(label):
        return time_kind(time[1] or time[2] or time[3])
    if _PER_SHARE.search(label) or _SHARE_PRICE.search(label):
        return Kind.PER_SHARE
    if _POINTS.search(label):
        return Kind.POINTS
    if _PERCENT.search(label):
        return Kind.PERCENT
    if _RATIO.search(label):
        return Kind.RATIO
    bare = re.sub(r"\([^)]*\)|\[[^]]*\]|[:*†‡]", " ", label).strip()
    if _PERCENT_LIKE.search(bare):
        return Kind.PERCENT_UNSTATED
    # The whole name must match: "customer deposits" and "staff costs" are money.
    return Kind.COUNT if _COUNT.fullmatch(" ".join(bare.split())) else None
