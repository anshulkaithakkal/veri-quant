"""Compare a number in a memo with what the source gives. Pure code, no model.

Three answers: it agrees, it does not, or the rules cannot tell. Where a rule is unclear,
the answer is that they cannot tell.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from veriquant.calculate import Result, is_cost
from veriquant.memo import Direction, Hedge, MemoNumber
from veriquant.units import SCALE_NAMES, SCALES, Kind, money, same_currency

ABOUT = Decimal("0.02")  # "about 13%" may be this far from the source
FAR = Decimal("0.10")  # beyond this, no reading of "about" helps


@dataclass(frozen=True)
class Outcome:
    agrees: bool | None  # None: cannot tell
    code: str | None = None
    reason: str = ""


AGREES = Outcome(True)

_NEGATIVE_WORDS = re.compile(
    r"\b(?:loss(?:es)?|deficit|negative|outflows?|used|shortfall|overdrawn)\b", re.I
)
_GOOD_WHEN_UP = re.compile(r"\b(?:revenues?|sales|profits?|income|earnings|margin|cash)\b", re.I)


def compare(number: MemoNumber, result: Result) -> Outcome:
    if number.value is None:
        return Outcome(None, "unreadable", f"code cannot read this number: {number.problem}.")
    if number.hedge is Hedge.UNCLEAR:
        return Outcome(
            None, "approximate", "the words around the number do not give a clear limit."
        )
    memo, term = number.unit, result.term
    if memo.kind in (Kind.PERCENT, Kind.PERCENT_UNSTATED):
        return _percent(number, result)
    if memo.kind is Kind.POINTS:
        if term.kind is Kind.POINTS:
            return _judge(number, result, Decimal(1))
        if term.kind is Kind.RATIO and term.is_change and not term.relative:
            return _judge(number, result, Decimal(100))
        return _other_kind("percentage points", term.kind)
    if memo.kind is Kind.RATIO:
        return (
            _judge(number, result, Decimal(1))
            if term.kind is Kind.RATIO
            else _other_kind("a ratio", term.kind)
        )
    if term.kind not in (Kind.AMOUNT, Kind.COUNT, Kind.PER_SHARE):
        # "The current ratio was 2.5" has no unit to go by.
        plain = memo.currency is None and memo.scale is None
        if plain and _judge(number, result, Decimal(1)).agrees:
            return AGREES
        return _other_kind("an amount", term.kind)
    if term.kind is Kind.COUNT and memo.currency:
        return _other_kind("money", term.kind)
    if memo.kind is Kind.PER_SHARE and term.kind is Kind.COUNT:
        return _other_kind("an amount per share", term.kind)
    return _amount(number, result)


def _other_kind(memo: str, source: Kind) -> Outcome:
    names = {
        Kind.AMOUNT: "an amount",
        Kind.COUNT: "a count",
        Kind.PER_SHARE: "an amount per share",
        Kind.POINTS: "percentage points",
        Kind.RATIO: "a ratio",
    }
    given = names.get(source, "a percentage")
    return Outcome(None, "not_comparable", f"the memo gives {memo}, the source gives {given}.")


def _percent(number: MemoNumber, result: Result) -> Outcome:
    term = result.term
    if term.kind is Kind.PERCENT:
        return _judge(number, result, Decimal(1))
    if term.kind is Kind.PERCENT_UNSTATED:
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
    if term.unknown:
        for factor in SCALES.values():
            if _same_size(number, result, Decimal(factor) / (memo_scale or 1)):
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
    return size if signs.agrees or size.agrees is False else _worse(signs, size)


def _worse(signs: Outcome, size: Outcome) -> Outcome:
    return size if size.agrees is None and signs.agrees is False else signs


_SIGNED = Outcome(None)


def _signs(number: MemoNumber, result: Result, value: Decimal) -> Outcome:
    """Whether the signs allow comparing sizes only."""
    assert number.value is not None
    direction, stated_change = _source_direction(result, value)
    if result.term.is_change or stated_change:
        return _directions(number, result, direction)
    ways = {number.direction, *(place.direction for place in result.places)}
    if result.is_direct and {Direction.UP, Direction.DOWN} <= ways:
        reason = "the size matches, but the memo and the source describe opposite directions."
        return Outcome(None, "sign", reason)
    if number.sign_unclear or (value < 0) == (number.value < 0):
        return AGREES
    cost = all(is_cost(place) for place in result.places) or (
        value < 0 and any(is_cost(place) for place in result.places)
    )
    if cost or (value < 0 and _NEGATIVE_WORDS.search(number.sentence)):
        return AGREES
    sides = ("negative", "positive") if value < 0 else ("positive", "negative")
    reason = f"the size matches, but the source is {sides[0]} and the memo reads as {sides[1]}."
    return Outcome(None, "sign", reason)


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
    return re.search(r"\b(?:change|growth|increase|decrease|variance)\b", label, re.I) is not None


def _directions(number: MemoNumber, result: Result, source: Direction) -> Outcome:
    assert number.value is not None
    said = number.direction
    names = " ".join(place.name for place in result.places)
    if said in (Direction.BETTER, Direction.WORSE):
        if _GOOD_WHEN_UP.search(names) and not any(is_cost(place) for place in result.places):
            said = Direction.UP if said is Direction.BETTER else Direction.DOWN
        else:
            reason = f'the size matches, but whether that is "{said}" is your call.'
            return Outcome(None, "definition", reason)
    if said in (None, Direction.UNCLEAR):
        same = (number.value < 0) == (source is Direction.DOWN)
        if said is None and same and not number.sign_unclear:
            return AGREES
        moved = "rise" if source is Direction.UP else "fall"
        reason = f"the size matches a {moved}, but the memo does not clearly say which way it went."
        return Outcome(None, "sign", reason)
    if number.value < 0 and said is Direction.UP:
        return Outcome(None, "sign", "the memo gives a negative number for a rise.")
    if said is source:
        return AGREES
    negative = all((place.cell.value or 0) < 0 for place in result.places)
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
    return amount_text(value, number.decimals, unit.currency, unit.scale)


def amount_text(value: Decimal, decimals: int, currency: str | None, scale: int | None) -> str:
    sign = "-" if value < 0 else ""
    name = SCALE_NAMES.get(scale or 1, "").removesuffix("s")
    ending = f" {name}" if scale and scale > 1 else ""
    return sign + money(f"{abs(value):,.{decimals}f}", currency) + ending


def source_value(number: MemoNumber, result: Result) -> str:
    """What the source gives, for "Source gives:": "$52.6 million" or "a rise of 9.8%"."""
    term = result.term
    value = term.value
    asked = number.unit.kind
    if term.kind in (Kind.AMOUNT, Kind.COUNT, Kind.PER_SHARE):
        scale = 1 if term.kind is Kind.PER_SHARE else result.scale
        text = amount_text(value / (scale or 1), result.decimals, term.currency, scale)
        if term.unknown:
            text += " (unit not stated)"
    elif asked is Kind.RATIO and term.kind is Kind.RATIO:
        text = f"{value:,.{max(number.decimals, 1)}f}x"
    else:
        value = value * 100 if term.kind is Kind.RATIO else value
        points = term.kind is Kind.POINTS or (term.is_change and not term.relative)
        ending = " percentage points" if points else "%"
        text = f"{value:,.{max(number.decimals, 1)}f}{ending}"
    if term.is_change:
        return f"a {'fall' if term.value < 0 else 'rise'} of {text.replace('-', '', 1)}"
    return text


def calculation_text(number: MemoNumber, result: Result) -> str | None:
    """The calculation with its result, "(37.1 - 33.8) / 33.8 = 9.76%", or None for one figure."""
    if result.is_direct:
        return None
    term = result.term
    if term.kind in (Kind.AMOUNT, Kind.COUNT, Kind.PER_SHARE):
        # Printed in the unit of its figures, so that the arithmetic can be followed.
        shown = term.value / ((result.scale if term.kind is Kind.AMOUNT else None) or 1)
        return f"{term.text} = {shown:,.{max(result.decimals, 1)}f}"
    decimals = max(number.decimals, 2)
    if term.kind is Kind.RATIO and number.unit.kind is Kind.RATIO:
        return f"{term.text} = {term.value:,.{decimals}f}"
    value = term.value * 100 if term.kind is Kind.RATIO else term.value
    points = term.kind is Kind.POINTS or (term.is_change and not term.relative)
    return f"{term.text} = {value:,.{decimals}f}{' points' if points else '%'}"
