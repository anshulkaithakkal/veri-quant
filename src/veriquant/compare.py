"""Compare a number in a memo with what the source gives. Pure code, no model.

Three answers: it agrees, it does not, or the rules cannot tell. Where a rule is unclear,
the answer is that they cannot tell.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from veriquant.calculate import SAME_UNIT, Result, is_cost
from veriquant.columns import (
    Version,
    is_cost_below_zero,
    is_plan_table,
    is_report,
    read_column,
    same_figure,
    way_between,
    way_of_variance,
)
from veriquant.memo import Direction, Hedge, MemoNumber
from veriquant.source import Place
from veriquant.units import SCALE_NAMES, SCALES, TIME_KINDS, Kind, money, same_currency, time_factor

ABOUT = Decimal("0.02")  # "about 13%" may be this far from the source
MINOR = Decimal("0.01")  # an error in the last digit that is smaller than this is minor
FAR = Decimal("0.10")  # beyond this, no reading of "about" helps


@dataclass(frozen=True)
class Outcome:
    agrees: bool | None  # None: cannot tell
    code: str | None = None
    reason: str = ""


AGREES = Outcome(True)

_NEGATIVE_WORDS = re.compile(
    r"\b(?:loss(?:es)?|lost|deficits?|negative|outflows?|used|use of|shortfall|overdrawn|accretion"
    r"|allowances?|reserves?|absorbed|consumed|write-?(?:off|down)s?|charges?|reduc(?:ed|es|tions?)|paid|spent"
    r"|offsets?|eliminat(?:ed|ions?))\b",
    re.I,
)
_LOSS = re.compile(r"\b(?:loss(?:es)?|lost|deficits?|outflows?)\b", re.I)
_GAIN = re.compile(r"\b(?:gains?|profits?|surplus|inflows?|earned|income)\b", re.I)
_MORE_THAN = re.compile(r"\b(?:than|above|below|exceed\w*|gap|difference|spread|between)\b", re.I)
_PER_UNIT = re.compile(
    r"\s*(?:(?:per|an?|each|(?:for|of|on)\s+(?:each|every))\s+(?!(?:day|week|month|quarter|year)\b)\w"
    r"|(?:on|for|of)\s+(?:the|a|each|every)\s+(?:\w+\s+)?dollar\b)",
    re.I,
)
_SIZE_ONLY = re.compile(r"\b(?:swing|accounted for|accounts for)\b", re.I)
# Measures that are good when they are positive. A charge or a reserve is not one of them.
_PROFIT = re.compile(
    r"\b(?:income|profits?|earnings|ebitda?|cash|results?|margins?|surplus|returns?)\b", re.I
)
_LOST = re.compile(
    r"\b(?:loss(?:es)?|lost|deficits?|negative|(?:net )?outflows?|used|shortfall|overdrawn"
    r"|in the red)\b",
    re.I,
)
_ASIDE = re.compile(r"\b(?:after|before|excluding|despite|including|net of|without)\b.*$", re.I)
_GOOD_WHEN_UP = re.compile(r"\b(?:revenues?|sales|profits?|income|earnings|margin|cash)\b", re.I)


def compare(number: MemoNumber, result: Result) -> Outcome:
    if number.value is None:
        return Outcome(None, "unreadable", f"code cannot read this number: {number.problem}.")
    if number.hedge is Hedge.UNCLEAR:
        return Outcome(
            None, "approximate", "the words around the number do not give a clear limit."
        )
    memo, term = number.unit, result.term
    if term.kind is Kind.RATIO and term.unknown:
        known = compare(number, replace(result, term=replace(term, unknown=None)))
        reason = "two tables are combined, and at least one of them does not state its unit."
        return known if known.agrees else Outcome(None, "unit_unknown", reason)
    if memo.kind in (Kind.PERCENT, Kind.PERCENT_UNSTATED):
        return _percent(number, result)
    if memo.kind is Kind.POINTS:
        if term.kind is Kind.POINTS:
            return _judge(number, result, Decimal(1))
        if term.kind is Kind.RATIO and term.is_change and not term.relative:
            return _judge(number, result, Decimal(100))
        # An index that goes from 100.0 to 124.3 rises 24.3 points. Those are not percentages.
        in_index = all(place.unit.scale in (None, 1) for place in result.places)
        plain = re.search(r"percent|basis|bps?\b|pp|%", number.text, re.I) is None
        if term.kind is Kind.AMOUNT and term.is_change and in_index and plain:
            return _judge(number, result, Decimal(1))
        return _other_kind("percentage points", term.kind)
    if memo.kind in TIME_KINDS:
        return _time(number, result)
    if memo.kind is Kind.RATIO:
        return (
            _judge(number, result, Decimal(1))
            if term.kind is Kind.RATIO
            else _other_kind("a ratio", term.kind)
        )
    if term.kind not in (Kind.AMOUNT, Kind.COUNT, Kind.PER_SHARE):
        # "The current ratio was 2.5" has no unit to go by.
        plain = memo.currency is None and memo.scale is None
        # "42 cents of every dollar" is a share.
        plain = plain or (_PER_UNIT.match(number.after) is not None and memo.scale in (None, 1))
        if (plain or _is_per_share(number, result)) and _judge(number, result, Decimal(1)).agrees:
            return AGREES
        return _other_kind("an amount", term.kind)
    if term.kind is Kind.COUNT and memo.currency:
        return _other_kind("money", term.kind)
    if memo.kind is Kind.PER_SHARE and term.kind is Kind.COUNT:
        return _other_kind("an amount per share", term.kind)
    return _amount(number, result)


_SHARES = re.compile(r"\b(?:shares?|diluted|basic|units?)\b", re.I)


def _is_per_share(number: MemoNumber, result: Result) -> bool:
    """Whether "$2.41 per share" is earnings divided by shares, both given in millions."""
    asked = number.unit.kind is Kind.PER_SHARE or re.search(r"\bEPS\b", number.claim) is not None
    if not asked or result.term.is_change or len(result.places) != 2:
        return False
    return _SHARES.search(f"{result.places[1].section} {result.places[1].name}") is not None


def _time(number: MemoNumber, result: Result) -> Outcome:
    """Compare a length of time: "10.8 years", "45 days"."""
    term, wanted = result.term, number.unit.kind
    if term.kind in TIME_KINDS:
        factor = time_factor(term.kind, wanted)
        if factor is None:
            reason = f"the memo is in {wanted}, the source is in {term.kind}."
            return Outcome(None, "not_comparable", reason)
        return _judge(number, result, factor)
    money = any(
        place.cell.currency or place.unit.kind is not Kind.AMOUNT for place in result.places
    )
    if money or not result.is_direct:
        return _other_kind(f"a number of {wanted}", term.kind)
    # "Average maturity | 10.8" in a table that never says that it means years.
    written = replace(result, term=replace(term, value=result.places[0].cell.value or Decimal(0)))
    factors = [factor for kind in TIME_KINDS if (factor := time_factor(kind, wanted))]
    if any(_same_size(number, written, factor) for factor in factors):
        reason = f"the digits match, but the source does not say that this is in {wanted}."
        return Outcome(None, "unit_unknown", reason)
    reason = f"the source gives {written.places[0].cell.digits} and does not say in what unit."
    return Outcome(None, "unit_unknown", reason)


def _other_kind(memo: str, source: Kind) -> Outcome:
    names = {
        Kind.AMOUNT: "an amount",
        Kind.COUNT: "a count",
        Kind.PER_SHARE: "an amount per share",
        Kind.POINTS: "percentage points",
        Kind.RATIO: "a ratio",
    }
    names |= {kind: f"a number of {kind}" for kind in TIME_KINDS}
    given = names.get(source, "a percentage")
    return Outcome(None, "not_comparable", f"the memo gives {memo}, the source gives {given}.")


def _percent(number: MemoNumber, result: Result) -> Outcome:
    term = result.term
    if term.kind is Kind.PERCENT:
        return _judge(number, result, Decimal(1))
    if term.kind is Kind.PERCENT_UNSTATED:
        if term.value >= 2 and _same_size(number, result, Decimal(1)):
            return _judge(number, result, Decimal(1))  # a margin of 40.0 can only be 40.0%
        if any(_same_size(number, result, factor) for factor in (Decimal(1), Decimal(100))):
            reason = "the digits match, but the source does not say that this is a percentage."
            return Outcome(None, "unit_unknown", reason)
        return _judge(number, result, Decimal(1))
    in_points = term.kind is Kind.POINTS
    if term.kind is Kind.RATIO and (term.relative or not term.is_change):
        return _judge(number, result, Decimal(100))
    if in_points or term.kind is Kind.RATIO:
        return _percent_or_points(number, result, Decimal(1) if in_points else Decimal(100))
    return _other_kind("a percentage", term.kind)


def _percent_or_points(number: MemoNumber, result: Result, factor: Decimal) -> Outcome:
    """The memo says "%" about a change that the source gives in percentage points."""
    points = result.term.value * factor
    base = result.term.base
    relative = result.term.value / base * 100 if base else None
    if relative is not None:
        both = f"{abs(points):.1f} percentage points, which is {abs(relative):.1f}%"
    else:
        both = f"{abs(points):.1f} percentage points, not percent"
    if _same_size(number, result, factor):
        return Outcome(False, "wrong_unit", f"the change is {both}.")
    if relative is not None and _within(number, abs(relative)):
        return Outcome(None, "definition", f"the change is {both}.")
    return Outcome(False, "mismatch", f"the change is {both}.")


def _amount(number: MemoNumber, result: Result) -> Outcome:
    term = result.term
    if not same_currency(number.unit.currency, term.currency):
        reason = f"the memo is in {number.unit.currency}, the source is in {term.currency}."
        return Outcome(None, "currency", reason)
    memo_scale = number.unit.scale
    if number.unit.kind is Kind.PER_SHARE and term.kind is Kind.AMOUNT and result.is_direct:
        return _per_share(number, result)
    if _same_things(number, result) or _same_digits(number, result):
        return _judge(number, result, 1 / Decimal(result.scale or 1))
    if term.unknown:
        if term.unknown == SAME_UNIT and _same_size(number, result, 1 / Decimal(memo_scale or 1)):
            return _judge(number, result, 1 / Decimal(memo_scale or 1))
        if implied_scale(number, result):
            reason = "the digits match, but the source does not state its unit."
            return Outcome(None, "unit_unknown", reason)
        return Outcome(False, "mismatch")
    outcome = _judge(number, result, 1 / Decimal(memo_scale or 1))
    if memo_scale is None and outcome.agrees is False:
        for name, factor in SCALES.items():
            if factor > 1 and _same_size(number, result, 1 / Decimal(factor)):
                reason = f"the digits match, but the memo does not say that this is in {name}."
                return Outcome(None, "unit_unknown", reason)
    if outcome.agrees is False and outcome.code == "mismatch":
        for power in (3, 6, 9, 12, -3, -6, -9, -12):
            if _same_size(number, result, Decimal(10) ** power / (memo_scale or 1)):
                return Outcome(False, "wrong_unit", "the digits are right, the unit is not.")
    return outcome


_PER_SHARE_ROW = re.compile(r"\b(?:basic|diluted|high|low|price)\b", re.I)


def _per_share(number: MemoNumber, result: Result) -> Outcome:
    """Compare "$1.96 per diluted share" with a row that does not say "per share".

    No unit of the table applies to such a row, and it says nothing about the unit of the others.
    """
    place = result.places[0]
    label = f"{place.section} {place.name} {place.heading}"
    paid = re.search(r"\bdividends?\b", label, re.I) and place.cell.decimals >= 2
    if not (paid or _PER_SHARE_ROW.search(label)):
        reason = "the source does not say that this is an amount per share."
        return Outcome(None, "not_comparable", reason)
    return _judge(number, result, 1 / Decimal(place.unit.scale or 1))


def implied_scale(number: MemoNumber, result: Result) -> int | None:
    """The unit the source must have if its digits are the memo's number."""
    for factor in SCALES.values():
        if _same_size(number, result, Decimal(factor) / (number.unit.scale or 1)):
            return factor
    return None


_MONEY = re.compile(
    r"\b(?:revenues?|sales|income|costs?|expenses?|rents?|profits?|earnings|value|debt|assets"
    r"|liabilit\w+|payments?|cash|capital)\b"
)
_COUNTED = re.compile(
    r"\s*(?!(?:in|for|and|versus|from|as|is|was|were|or|to|of|at)\b)((?:[a-z-]+\s+){0,2}?)([a-z]{3,}s|feet|people|staff|personnel)\b"
)


def _same_digits(number: MemoNumber, result: Result) -> bool:
    """Whether memo and source write the same digits, and there is no unit to disagree about."""
    unit = number.unit
    if not result.is_direct or unit.scale:
        return False
    if number.formula:  # "(5,692 - 5,120) / 5,120" is written in the unit of its table
        return _same_size(number, result, 1 / Decimal(result.scale or 1))
    if not result.term.unknown or not _same_size(number, result, Decimal(1)):
        return False
    if unit.currency:  # "$96.50" with its cents is a price, not $96.50 million
        return number.decimals == 2 == result.places[0].cell.decimals
    return not result.term.currency


def no_unit_stated(number: MemoNumber, result: Result) -> bool:
    """Whether only equal digits speak for a match, so that a reader should know."""
    bare = number.unit.kind is Kind.AMOUNT and not number.unit.scale
    if re.search(r"\bper (?:\w+ )?share\b|\bEPS\b", number.claim, re.I):
        return False
    counted = number.decimals == 0 and _COUNTED.match(number.after)
    return bool(bare and result.is_direct and result.term.unknown and not counted)


def _same_things(number: MemoNumber, result: Result) -> bool:
    """Whether the memo counts things: "294 sites" needs no unit, whatever the money is in."""
    unit, counted = number.unit, _COUNTED.match(number.after)
    if unit.currency or unit.scale or number.decimals or not counted:
        return False
    if not result.is_direct or not _same_size(number, result, 1 / Decimal(result.scale or 1)):
        return False
    place = result.places[0]
    if place.unit.currency and place.cell.currency:
        return False
    if place.unit.scale is None:
        return True
    # The table is in millions of dollars. Only a row that is called "sites" is not.
    names = f"{place.name} {place.section} {place.heading}".lower()
    named = re.search(rf"\b{re.escape(counted[2])}\b", names) is not None
    return place.unit.currency is not None and named and not _MONEY.search(names)


# --- one unit on both sides ---------------------------------------------------


def _half(number: MemoNumber) -> Decimal:
    return Decimal(5).scaleb(-number.decimals - 1)


def _within(number: MemoNumber, size: Decimal) -> bool:
    assert number.value is not None
    return abs(size - abs(number.value)) <= _half(number)


def _same_size(number: MemoNumber, result: Result, factor: Decimal) -> bool:
    return _within(number, abs(result.term.value * factor))


def _judge(number: MemoNumber, result: Result, factor: Decimal) -> Outcome:
    """Compare after multiplying the source by `factor` to get the memo's unit."""
    assert number.value is not None
    written = number.value
    value, low, high = (part * factor for part in (result.term.value, result.low, result.high))
    signs = _signs(number, result, value)
    if signs.agrees is None and signs.code is None:  # compare the signed values
        return _sizes(number, written, value, low, high)
    if value < 0:
        value, low, high = -value, -high, -low
    size = _sizes(number, abs(written), value, low, high)
    # A wrong size is wrong whatever the sign; a right size is only as good as the sign.
    if size.code == "last_digit" and not signs.agrees:
        return signs if signs.agrees is None else Outcome(False, "mismatch")
    return size if signs.agrees or size.agrees is False else _worse(signs, size)


def _worse(signs: Outcome, size: Outcome) -> Outcome:
    return size if size.agrees is None and signs.agrees is False else signs


_SIGNED = Outcome(None)


def _signs(number: MemoNumber, result: Result, value: Decimal) -> Outcome:
    """Whether the signs allow comparing sizes only."""
    assert number.value is not None
    if result.is_direct and (outcome := _variance(number, result.places[0], value)):
        return outcome
    if outcome := _against_budget(number, result):
        return outcome
    direction, stated_change = _source_direction(result, value)
    if result.is_direct and number.direction in (Direction.UP, Direction.DOWN):
        # "Cash is down $1.6 million", from a row called "Net cash movement".
        stated_change |= re.search(r"\bmovement\b", result.places[0].name, re.I) is not None
    if result.is_movement or stated_change:
        return _directions(number, result, direction)
    if result.term.is_change:
        return _difference(number, result, value)
    ways = {number.direction, *(place.direction for place in result.places)}
    if result.is_direct and {Direction.UP, Direction.DOWN} <= ways:
        reason = "the size matches, but the memo and the source describe opposite directions."
        return Outcome(None, "sign", reason)
    names = " ".join(place.name for place in result.places)
    about_profit = _PROFIT.search(names) is not None and not any(map(is_cost, result.places))
    own = _ASIDE.sub("", number.claim)  # "EBITDA was $30 million after charges" is no charge
    # A label such as "Net income (loss)" or "provided by (used in)" covers both signs.
    named_loss = _LOST.search(re.sub(r"\([^)]*\)", " ", names))
    if about_profit and min(value, number.value) > 0 and _LOST.search(own) and not named_loss:
        reason = "the memo speaks of a loss or an outflow, the source figure is positive."
        return Outcome(None, "sign", reason)
    if number.sign_unclear or (value < 0) == (number.value < 0):
        return AGREES
    if value < 0 and result.is_direct and is_cost_below_zero(result.places[0]):
        return AGREES
    if value < 0 and all(map(_is_debt_below_zero, result.places)) and _DEBT.search(number.sentence):
        return AGREES
    cost = all(is_cost(place) for place in result.places) or (
        value < 0 and any(is_cost(place) for place in result.places)
    )
    if value < 0 and not _GAIN.search(number.claim) and _SIZE_ONLY.search(number.claim):
        return AGREES
    # "a gain of $5 million" is not a loss of $5 million, whatever else the sentence speaks of.
    gain = _GAIN.search(number.claim) and not _NEGATIVE_WORDS.search(number.claim)
    if gain and any(_LOSS.search(place.name) for place in result.places):
        cost = False
    words = _LOST if about_profit else _NEGATIVE_WORDS
    # The sentence counts only if the figure's own words name nothing: "$5 and $4 million".
    said = (
        own if about_profit or re.search(r"[a-z]{4,}\s+(?:was|were|of)\b", own) else number.sentence
    )
    if cost or (value < 0 and not gain and words.search(said)):
        return AGREES
    sides = ("negative", "positive") if value < 0 else ("positive", "negative")
    reason = f"the size matches, but the source is {sides[0]} and the memo reads as {sides[1]}."
    return Outcome(None, "sign", reason)


def _variance(number: MemoNumber, place: Place, value: Decimal) -> Outcome | None:
    """The direction of a figure from a variance column, or None if it is not from one."""
    if not is_report(place) or read_column(place.heading).version is not Version.VARIANCE:
        return None
    assert number.value is not None
    if number.labels:  # a table shows the sign, as the source does
        same = (value < 0) == (number.value < 0) or number.sign_unclear
        return AGREES if same else Outcome(None, "sign", "the memo and the source differ in sign.")
    right, reason = way_of_variance(number.claim, place)
    if right is None:
        return Outcome(None, "sign", f"the size matches, but {reason}")
    if right:
        return AGREES
    return Outcome(False, "wrong_direction", f"the size is right, the direction is not: {reason}")


def _against_budget(number: MemoNumber, result: Result) -> Outcome | None:
    """The direction of "an actual figure less its budget", or None for another calculation."""
    if not result.term.is_change or len(result.places) != 2 or number.labels:
        return None
    first, second = result.places
    if same_figure(first, second) and is_plan_table(first) != is_plan_table(second):
        pair = (second, first) if is_plan_table(first) else (first, second)
        return _way_between(number, *pair)
    if first.prose or (first.source, first.row) != (second.source, second.row):
        return None
    versions = [read_column(place.heading).version for place in result.places]
    if Version.PLAN not in versions or versions[0] is versions[1] or not is_report(first):
        return None
    actual, plan = result.places if versions[1] is Version.PLAN else reversed(result.places)
    return _way_between(number, actual, plan)


def _way_between(number: MemoNumber, actual: Place, plan: Place) -> Outcome:
    assert actual.cell.value is not None and plan.cell.value is not None
    about_result = _PROFIT.search(actual.name) is not None
    cost = is_cost_below_zero(actual)
    values = actual.cell.value, plan.cell.value
    right, reason = way_between(number.claim, *values, cost, about_result)
    if right is None:
        return Outcome(None, "sign", f"the size matches, but {reason}")
    if right:
        return AGREES
    return Outcome(False, "wrong_direction", f"the size is right, the direction is not: {reason}")


_DEBT = re.compile(
    r"\b(?:debts?|borrowings?|loans?|overdrafts?|owed?|(?:credit )?facilit(?:y|ies))\b", re.I
)


def _is_debt_below_zero(place: Place) -> bool:
    """Whether a table shows debt as a negative number: "Net debt" of (2,658), a loan of (4,500).

    Without another debt in brackets, a negative net debt could be net cash.
    """
    if place.table is None or not _DEBT.search(place.name):
        return False
    column = place.column - 1
    others = [
        row.cells[column].value
        for number, row in enumerate(place.table.rows, 1)
        if number != place.row and _DEBT.search(row.name) and column < len(row.cells)
    ]
    known = [other for other in others if other]
    return bool(known) and all(other < 0 for other in known)


def _difference(number: MemoNumber, result: Result, value: Decimal) -> Outcome:
    """One row minus another. It has a size, but it did not rise or fall."""
    assert number.value is not None
    comparing = _MORE_THAN.search(number.sentence) is not None
    if number.direction is not None and not comparing:
        reason = "the calculation is one row minus another, not a change over time."
        return Outcome(None, "definition", reason)
    # "$5 million lower than Rail" is Rail minus Road, or Road minus Rail with a minus.
    lower = number.direction is Direction.DOWN
    if (value < 0) == (lower or number.value < 0) or (comparing and number.direction is None):
        return AGREES
    return Outcome(None, "sign", "the size matches, but it is unclear which of the two is larger.")


def _source_direction(result: Result, value: Decimal) -> tuple[Direction, bool]:
    """Which way the source moves, and whether a single figure is itself a change."""
    up = value > 0
    if result.is_direct:
        place = result.places[0]
        said = place.direction
        if said in (Direction.UP, Direction.DOWN):
            # "fell 5%" and "fell (5)%" both mean down.
            return Direction(said), place.unit.kind is not Kind.AMOUNT or _is_change(place.name)
        return Direction.UP if up else Direction.DOWN, _is_change(f"{place.name} {place.heading}")
    return Direction.UP if up else Direction.DOWN, False


def _is_change(label: str) -> bool:
    return (
        re.search(r"\b(?:change|growth|increase|decrease|variance|delta)\b", label, re.I)
        is not None
    )


def _directions(number: MemoNumber, result: Result, source: Direction) -> Outcome:
    assert number.value is not None
    said = number.direction
    if number.is_level:
        # Unless it is one thing minus another, all for the year in which it ended there.
        reason = "the memo says where it ended, the calculation gives by how much it moved."
        return Outcome(None, "definition", reason)
    names = " ".join(place.name for place in result.places)
    if said in (Direction.BETTER, Direction.WORSE):
        if _GOOD_WHEN_UP.search(names) and not any(is_cost(place) for place in result.places):
            said = Direction.UP if said is Direction.BETTER else Direction.DOWN
        else:
            reason = f'the size matches, but whether that is "{said}" is your call.'
            return Outcome(None, "definition", reason)
    if number.only_size and not result.term.relative:
        return AGREES
    if said in (None, Direction.UNCLEAR):
        same = (number.value < 0) == (source is Direction.DOWN)
        if said is None and same and not number.sign_unclear:
            return AGREES
        moved = "rise" if source is Direction.UP else "fall"
        reason = f"the size matches a {moved}, but the memo does not clearly say which way it went."
        return Outcome(None, "sign", reason)
    if number.value < 0 and said is Direction.UP:
        return Outcome(None, "sign", "the memo gives a negative number for a rise.")
    negative = all((place.cell.value or 0) < 0 for place in result.places)
    deficit = negative and re.search(r"\bdeficits?\b", names, re.I) and not result.is_direct
    if said is source and not deficit:
        return AGREES
    if negative and not result.is_direct and not all(is_cost(p) for p in result.places):
        reason = "both figures are negative, so it is unclear which way counts as up."
        return Outcome(None, "sign", reason)
    return Outcome(False, "wrong_direction", "the size is right, the direction is not.")


def _sizes(
    number: MemoNumber, written: Decimal, value: Decimal, low: Decimal, high: Decimal
) -> Outcome:
    half = _half(number)
    hedge = number.hedge
    could_round = low < written + half and high > written - half
    if hedge in _LIMITS:
        return _limit(hedge, written, value, low, high)
    if abs(value - written) <= half:
        return AGREES
    gap = abs(value - written) / abs(value) if value else Decimal(1)
    if hedge in (Hedge.ABOUT, Hedge.NEARLY) and gap <= FAR:
        if gap <= ABOUT and not (hedge is Hedge.NEARLY and value > written):
            return AGREES
        given = value_text_of(number, value)
        reason = f'the source gives {given}. Whether that is "{hedge} {number.text}" is your call.'
        return Outcome(None, "approximate", reason)
    if could_round:
        reason = "rounding in the source's own figures could explain the difference."
        return Outcome(None, "rounding", reason)
    if number.decimals == 0 and written and written % 10 == 0:
        zeros = len(str(abs(int(written)))) - len(str(abs(int(written))).rstrip("0"))
        if abs(value - written) <= Decimal(5).scaleb(zeros - 1):
            reason = f"{number.text} matches only if its last zeros come from rounding."
            return Outcome(None, "rounding", reason)
    step = Decimal(1).scaleb(-number.decimals)
    rounded = value.quantize(step, ROUND_HALF_UP)
    if abs(rounded - written) == step and gap <= MINOR:
        reason = f"last digit: the source gives {value_text_of(number, rounded)}."
        return Outcome(False, "last_digit", reason)
    return Outcome(False, "mismatch")


_LIMITS: dict[Hedge | None, Callable[[Decimal, Decimal], bool]] = {
    Hedge.OVER: lambda value, limit: value > limit,
    Hedge.AT_LEAST: lambda value, limit: value >= limit,
    Hedge.UNDER: lambda value, limit: value < limit,
    Hedge.AT_MOST: lambda value, limit: value <= limit,
}


def _limit(hedge: Hedge, limit: Decimal, value: Decimal, low: Decimal, high: Decimal) -> Outcome:
    holds = _LIMITS[hedge]
    if holds(value, limit):
        if not value or abs(value - limit) / abs(value) <= FAR:
            return AGREES
        reason = f'the source is on the right side of "{hedge}", but more than 10% away.'
        return Outcome(None, "approximate", reason)
    if holds(low, limit) or holds(high, limit):
        reason = "rounding in the source's own figures could explain the difference."
        return Outcome(None, "rounding", reason)
    return Outcome(False, "mismatch", f'the source is on the wrong side of "{hedge}".')


# --- writing values -----------------------------------------------------------


def value_text_of(number: MemoNumber, value: Decimal) -> str:
    """A value in the memo's own unit: "12.2%"."""
    decimals = max(number.decimals, 1)
    unit = number.unit
    if unit.kind in (Kind.PERCENT, Kind.PERCENT_UNSTATED):
        return f"{value:,.{decimals}f}%"
    if unit.kind is Kind.POINTS:
        return f"{value:,.{decimals}f} percentage points"
    if unit.kind is Kind.RATIO:
        return f"{value:,.{decimals}f}x"
    if unit.kind in TIME_KINDS:
        return f"{value:,.{number.decimals}f} {unit.kind}"
    return amount_text(value, number.decimals, unit.currency, unit.scale)


def amount_text(value: Decimal, decimals: int, currency: str | None, scale: int | None) -> str:
    sign = "-" if value < 0 else ""
    name = SCALE_NAMES.get(scale or 1, "").removesuffix("s")
    ending = f" {name}" if scale and scale > 1 else ""
    return sign + money(f"{abs(value):,.{decimals}f}", currency) + ending


def _shown_in(result: Result) -> tuple[int | None, int]:
    """The unit and decimals to print an amount in: $2.41 a share, not $0.0 million."""
    if result.term.kind is Kind.PER_SHARE:
        return 1, result.decimals
    scale, value = result.scale, abs(result.term.value)
    if scale and scale > 1 and 0 < value < 1000 and value < Decimal(scale).scaleb(-result.decimals):
        return 1, max(result.decimals, 2)
    return scale, result.decimals


def source_value(number: MemoNumber, result: Result) -> str:
    """What the source gives, for "Source gives:": "$52.6 million" or "a rise of 9.8%"."""
    term = result.term
    value = term.value
    asked = number.unit.kind
    if term.kind in (Kind.AMOUNT, Kind.COUNT, Kind.PER_SHARE):
        scale, decimals = _shown_in(result)
        text = amount_text(value / (scale or 1), decimals, term.currency, scale)
        if term.unknown:
            text += " (unit not stated)"
    elif term.kind in TIME_KINDS:
        text = f"{value:,.{result.decimals}f} {term.kind}"
    elif asked is Kind.RATIO and term.kind is Kind.RATIO:
        text = f"{value:,.{max(number.decimals, 1)}f}x"
    else:
        value = value * 100 if term.kind is Kind.RATIO else value
        points = term.kind is Kind.POINTS or (term.is_change and not term.relative)
        ending = " percentage points" if points else "%"
        text = f"{value:,.{max(number.decimals, 1)}f}{ending}"
    if result.is_movement:
        return f"a {'fall' if term.value < 0 else 'rise'} of {text.replace('-', '', 1)}"
    return text


def calculation_text(number: MemoNumber, result: Result) -> str | None:
    """The calculation with its result, "(37.1 - 33.8) / 33.8 = 9.76%", or None for one figure."""
    if result.is_direct:
        return None
    term = result.term
    if term.kind in (Kind.AMOUNT, Kind.COUNT, Kind.PER_SHARE):
        # Printed in the unit of its figures, so that the arithmetic can be followed.
        scale, decimals = _shown_in(result) if term.kind is Kind.AMOUNT else (1, result.decimals)
        return f"{term.text} = {term.value / (scale or 1):,.{max(decimals, 1)}f}"
    decimals = max(number.decimals, 2)
    if term.kind in TIME_KINDS:
        return f"{term.text} = {term.value:,.{max(result.decimals, 1)}f} {term.kind}"
    if term.kind is Kind.RATIO and number.unit.kind is Kind.RATIO:
        return f"{term.text} = {term.value:,.{decimals}f}"
    value = term.value * 100 if term.kind is Kind.RATIO else term.value
    points = term.kind is Kind.POINTS or (term.is_change and not term.relative)
    return f"{term.text} = {value:,.{decimals}f}{' points' if points else '%'}"
