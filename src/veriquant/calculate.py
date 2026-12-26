"""Run a calculation over addresses, keeping track of units and rounding.

    subtract(A5.3, A5.2), divide(#0, A5.2)

The steps come from a model, so they are untrusted: no `eval`, no made-up constants, and
units must fit together. Every failure is a `CalculationError` with a reason code.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal

from veriquant.dsl import DSLError, split_steps
from veriquant.library import ADDRESS, Library
from veriquant.source import Place, years_in
from veriquant.units import SCALE_NAMES, TIME_KINDS, Kind, same_currency

_REFERENCE = re.compile(r"#([0-9]{1,3})")
_CONSTANT = re.compile(r"(?:const_)?([0-9]{1,4})")
_GROWTH = re.compile(
    r"growth_rate\(\s*([A-Z][0-9]+\.[0-9]+)\s*,\s*([A-Z][0-9]+\.[0-9]+)\s*,\s*([0-9]{1,2})\s*\)"
)
_PRICE = re.compile(r"\b(?:price|(?:cost|rate|amount) per)\b", re.I)
MAX_STEPS = 40

# Rows that tables show in brackets and sentences write without a sign.
_COST = re.compile(
    r"\b(?:costs?|expenses?|loss(?:es)?|tax(?:es)?|depreciation|amorti[sz]ation|impairments?"
    r"|charges?|write-?(?:off|down)s?|dividends|repurchases?|buybacks?|capex|expenditures?"
    r"|purchases?|payments?|repayments?|used|outflows?|provisions?|interest paid|accretion"
    r"|allowances?|reserves?|discounts?|deductions?|treasury (?:stock|shares))\b",
    re.I,
)
_NOT_COST = re.compile(
    r"\b(?:income|profits?|earnings|before|after|net of|credits?|gains?|benefits?|ebitda?)\b", re.I
)


SAME_UNIT = "same unit"  # for `Term.unknown`: right only if both figures have the same unit


class CalculationError(ValueError):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


@dataclass(frozen=True)
class Term:
    """A value with its unit. Amounts are in ones, percentages in percent, ratios as fractions."""

    value: Decimal
    kind: Kind
    text: str
    currency: str | None = None
    unknown: str | None = None  # the table whose unit is not stated, so `value` is in its digits
    addends: int = 1
    is_change: bool = False  # the result of a subtraction
    relative: bool = False  # a change divided by its base
    base: Decimal | None = None  # what a change is measured from
    constant: bool = False
    price: Decimal | None = None  # the digits of a row called "price", which no scale applies to
    years: int | None = None  # for a growth rate: the number of years between its two figures


@dataclass(frozen=True)
class Result:
    term: Term
    low: Decimal  # what the rounding of the source's own figures allows
    high: Decimal
    places: tuple[Place, ...]  # the figures used, in the order they are used

    @property
    def is_direct(self) -> bool:
        """Whether this is one figure as the source shows it."""
        return len(self.places) == 1 and self.term.text == _shown(self.places[0], False)

    @property
    def is_movement(self) -> bool:
        """Whether this is a change over time, and not one row minus another at one moment."""
        if not self.term.is_change:
            return False
        rows = {(place.section, place.name) for place in self.places}
        # Two tables with a 2025 column each: cash flow from one, less investment from the other.
        columns = {tuple(years_in(p.heading)) or (p.source, p.heading) for p in self.places}
        in_table = not any(place.prose for place in self.places)
        dated = any(re.search(r"\b(?:19|20)\d\d\b", place.name) for place in self.places)
        return not (in_table and len(rows) > 1 and len(columns) == 1 and not dated)

    @property
    def scale(self) -> int | None:
        """The unit to show an amount in: the one of the source, if there is only one."""
        scales = {place.unit.scale for place in self.places if place.unit.kind is Kind.AMOUNT}
        return scales.pop() if len(scales) == 1 else None

    @property
    def decimals(self) -> int:
        return max(place.cell.decimals for place in self.places)


def is_cost(place: Place) -> bool:
    name = re.sub(r"\bincome tax", "tax", place.name, flags=re.I)
    return bool(_COST.search(name)) and not _NOT_COST.search(name)


def calculate(calculation: str, library: Library, losses: bool = False) -> Result:
    """Run a calculation, or look up a single address.

    `losses` says that the memo speaks of losses, so that negative figures go by their size.
    """
    calculation = calculation.strip()
    addresses = list(dict.fromkeys(ADDRESS.findall(calculation)))
    if not addresses:
        raise CalculationError("bad_calculation", "the calculation uses no figure from the sources")
    places: dict[str, Place] = {}
    for address in addresses:
        place = library.find(address)
        if place is None or place.cell.value is None:
            raise CalculationError("bad_evidence", f"there is no figure at {address}")
        places[address] = place

    exact = _run(calculation, places, {}, losses)
    low = high = exact.value
    for address, place in places.items():
        half = Decimal(5).scaleb(-place.cell.decimals - 1)
        moved = [
            _run(calculation, places, {address: shift}, losses).value for shift in (-half, half)
        ]
        low -= max(Decimal(0), exact.value - min(moved))
        high += max(Decimal(0), max(moved) - exact.value)
    return Result(exact, low, high, tuple(places.values()))


def _run(
    calculation: str, places: Mapping[str, Place], shifts: Mapping[str, Decimal], losses: bool
) -> Term:
    # Costs shown in brackets: "costs rose 2.7%" is about their size.
    values = [place.cell.value for place in places.values() if place.cell.value is not None]
    sizes = all(value < 0 for value in values) and (
        losses or all(is_cost(place) for place in places.values())
    )
    mixed = len({p.unit.scale for p in places.values() if p.unit.kind is Kind.AMOUNT}) > 1
    terms = {
        address: _term(place, shifts.get(address, Decimal(0)), sizes and len(places) > 1, mixed)
        for address, place in places.items()
    }
    if calculation in terms:
        return terms[calculation]
    if growth := _GROWTH.fullmatch(calculation):
        first, last = growth[1], growth[2]
        _check_years(places[first], places[last], int(growth[3]))
        return _growth_rate(terms[first], terms[last], int(growth[3]))
    try:
        steps = split_steps(calculation)
    except DSLError as error:
        raise CalculationError(
            "bad_calculation", f"the calculation is not valid: {error}"
        ) from None
    if len(steps) > MAX_STEPS:
        raise CalculationError("bad_calculation", "the calculation has too many steps")
    results: list[Term] = []
    for op, arguments in steps:
        first, second = (_argument(argument, terms, results) for argument in arguments)
        if op not in _OPERATIONS:
            raise CalculationError("bad_calculation", f"{op} is not allowed here")
        try:
            results.append(_OPERATIONS[op](first, second))
        except ArithmeticError:
            raise CalculationError(
                "definition", "the calculation divides by zero or is out of range"
            ) from None
    return results[-1]


def _term(place: Place, shift: Decimal, size_only: bool, name_scale: bool) -> Term:
    assert place.cell.value is not None
    value = place.cell.value + shift
    if size_only:
        value = abs(value)
    kind = place.unit.kind
    if place.counts_shares:
        kind = Kind.COUNT
    text = _shown(place, size_only)
    if name_scale and place.unit.scale in SCALE_NAMES and place.unit.scale != 1:
        text += f" {SCALE_NAMES[place.unit.scale]}"
    return Term(
        value * (place.unit.scale or 1),
        kind,
        text,
        place.unit.currency,
        place.unit_key if place.unit.scale is None else None,
        price=value if _PRICE.search(f"{place.name} {place.heading}") else None,
    )


def _shown(place: Place, size_only: bool) -> str:
    digits = place.cell.digits.lstrip("-") if size_only else place.cell.digits
    return digits + ("%" if place.unit.kind is Kind.PERCENT else "")


def _argument(argument: str, terms: Mapping[str, Term], results: list[Term]) -> Term:
    if argument in terms:
        return terms[argument]
    if reference := _REFERENCE.fullmatch(argument):
        if int(reference[1]) >= len(results):
            raise CalculationError(
                "bad_calculation", f"{argument} refers to a step that is not there"
            )
        return results[int(reference[1])]
    if constant := _CONSTANT.fullmatch(argument):
        return Term(Decimal(constant[1]), Kind.RATIO, constant[1], constant=True)
    raise CalculationError("bad_evidence", f"{argument} is not a figure in the sources")


def _wrapped(term: Term) -> str:
    return f"({term.text})" if " " in term.text or term.text.startswith("-") else term.text


def _must_fit(first: Term, second: Term) -> None:
    if first.constant or second.constant:
        number = first.text if first.constant else second.text
        raise CalculationError("bad_calculation", f"the calculation uses {number}, not in a source")
    if first.kind is not second.kind:
        raise CalculationError(
            "not_comparable", f"the calculation mixes {_what(first)} and {_what(second)}"
        )
    if not same_currency(first.currency, second.currency):
        raise CalculationError(
            "currency", f"the calculation mixes {first.currency} and {second.currency}"
        )
    if first.unknown != second.unknown:
        raise CalculationError("unit_unknown", "one of the tables does not state its unit")


def _what(term: Term) -> str:
    return {
        Kind.AMOUNT: "an amount",
        Kind.COUNT: "a count",
        Kind.PER_SHARE: "a per-share amount",
        Kind.POINTS: "percentage points",
        Kind.RATIO: "a ratio",
        **{kind: f"a number of {kind}" for kind in TIME_KINDS},
    }.get(term.kind, "a percentage")


def _add(first: Term, second: Term) -> Term:
    _must_fit(first, second)
    return replace(
        first,
        value=first.value + second.value,
        text=f"{first.text} + {_wrapped(second)}",
        currency=first.currency or second.currency,
        addends=first.addends + second.addends,
        is_change=False,
    )


def _subtract(first: Term, second: Term) -> Term:
    text = f"{_wrapped(first)} - {_wrapped(second)}"
    if second.constant and second.value == 1 and first.kind is Kind.RATIO and not first.constant:
        # 431.0 / 412.6 - 1
        return replace(
            first, value=first.value - 1, text=text, is_change=True, relative=True, addends=1
        )
    _must_fit(first, second)
    return Term(
        first.value - second.value,
        Kind.POINTS if first.kind is Kind.PERCENT else first.kind,
        text,
        first.currency or second.currency,
        first.unknown,
        is_change=True,
        base=second.value,
    )


def _check_years(first: Place, last: Place, years: int) -> None:
    """The model gives the number of years. It counts only if the source's own years confirm it."""
    found = [
        years_in(place.heading) or years_in(place.name) or years_in(place.quote)
        for place in (first, last)
    ]
    if any(len(each) != 1 for each in found):
        raise CalculationError(
            "bad_calculation", "the source does not give one year for each end of the growth rate"
        )
    start, end = (next(iter(each)) for each in found)
    if years < 1 or end - start != years:
        raise CalculationError(
            "bad_calculation", f"the growth rate covers {end - start} years, not {years}"
        )


def _growth_rate(first: Term, last: Term, years: int) -> Term:
    """Compound growth per year: (last / first)^(1/years) - 1."""
    _must_fit(first, last)
    if first.value <= 0 or last.value <= 0:
        raise CalculationError(
            "definition", "a growth rate from or to a negative number has no agreed meaning"
        )
    rate = (last.value / first.value) ** (1 / Decimal(years)) - 1
    text = f"({_wrapped(last)} / {_wrapped(first)})^(1/{years}) - 1"
    return Term(rate, Kind.RATIO, text, is_change=True, relative=True, years=years)


def _divide(first: Term, second: Term) -> Term:
    text = f"{_wrapped(first)} / {_wrapped(second)}"
    if second.constant and not first.constant and second.value == first.addends > 1:
        return replace(first, value=first.value / second.value, text=text, addends=1)
    per = {first.kind, second.kind} == {Kind.AMOUNT, Kind.COUNT} and second.kind is Kind.COUNT
    if per and second.unknown and not first.unknown:
        raise CalculationError("unit_unknown", "one of the tables does not state its unit")
    if per:
        # Millions per million shares are dollars per share. If neither unit is stated, that both
        # are the same is for the comparison to confirm.
        unknown = SAME_UNIT if second.unknown else first.unknown
        return Term(first.value / second.value, Kind.AMOUNT, text, first.currency, unknown)
    change = first.is_change and first.base == second.value
    if change and first.kind is Kind.POINTS and second.kind is Kind.PERCENT:
        first = replace(first, kind=Kind.PERCENT)
    unknown = None
    if first.kind is second.kind and first.unknown != second.unknown:
        # A share needs no unit, only the same one in both tables. The comparison confirms that.
        unknown = SAME_UNIT
        first, second = replace(first, unknown=None), replace(second, unknown=None)
    _must_fit(first, second)
    if change and second.value <= 0:
        raise CalculationError(
            "definition", "a percent change from zero or a negative number has no agreed meaning"
        )
    return Term(
        first.value / second.value,
        Kind.RATIO,
        text,
        unknown=unknown,
        is_change=change,
        relative=change,
    )


def _multiply(first: Term, second: Term) -> Term:
    text = f"{_wrapped(first)} x {_wrapped(second)}"
    if second.constant and second.value == 100 and first.kind is Kind.RATIO and not first.constant:
        kind = Kind.POINTS if first.is_change and not first.relative else Kind.PERCENT
        return replace(first, value=first.value * 100, kind=kind, text=text, addends=1)
    if first.constant or second.constant:
        _must_fit(first, second)
    for part, whole in ((first, second), (second, first)):
        if part.kind in (Kind.PERCENT, Kind.RATIO):
            share = part.value / 100 if part.kind is Kind.PERCENT else part.value
            return Term(share * whole.value, whole.kind, text, whole.currency, whole.unknown)
        if part.kind is Kind.COUNT and whole.kind is Kind.PER_SHARE and not part.unknown:
            return Term(part.value * whole.value, Kind.AMOUNT, text, whole.currency)
        if whole.price is not None and part.price is None and part.kind in _MONEY_OR_COUNT:
            amount = part.value * whole.price
            return Term(amount, Kind.AMOUNT, text, whole.currency or part.currency, part.unknown)
    raise CalculationError(
        "not_comparable", f"the calculation multiplies {_what(first)} by {_what(second)}"
    )


_MONEY_OR_COUNT = (Kind.AMOUNT, Kind.COUNT)
_OPERATIONS = {"add": _add, "subtract": _subtract, "multiply": _multiply, "divide": _divide}
