"""Whether the figure the model points to is the one the memo's words fit best.

The model may point to the wrong row, column, table or year and still say "same". So code
looks at the other figures in the sources. If one of them fits the words of the claim better, or
the claim is of another kind than the figure, a person must look.

Like `describe`, these checks can only take "proven" away.
"""

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from decimal import Decimal
from functools import lru_cache

from veriquant.calculate import Result, is_cost
from veriquant.columns import (
    Version,
    is_plan_table,
    is_report,
    read_column,
    same_figure,
    says_variance,
    says_year_to_date,
)
from veriquant.describe import Doubt, plain_years, words_of
from veriquant.library import Library
from veriquant.memo import DIRECTIONS, Direction, MemoNumber
from veriquant.periods import (
    Period,
    covers_whole_year,
    differ,
    is_part_of_year,
    of_place,
    of_result,
    period_in,
    when,
    without_base_part,
    years_back,
)
from veriquant.source import Place, years_in
from veriquant.units import PERCENT_KINDS, Kind


def objection(
    number: MemoNumber, result: Result, library: Library, source_measure: str, source_period: str
) -> Doubt | None:
    """The first sign that the memo means another figure or another kind of figure, or None.

    `source_measure` and `source_period` are the model's own words for what it found. If they
    already contradict the memo, its "same" is worth nothing.
    """
    checks: tuple[Callable[[], Doubt | None], ...] = (
        lambda: _headless(result),
        lambda: _negated(number),
        lambda: _left_aside(number, result),
        lambda: _moves(number, result, library),
        lambda: _kind(number, result),
        lambda: _parts_of_years(number, result, source_period),
        lambda: _dates(number, result),
        lambda: _at_start(number, result),
        lambda: _nearest_year(number, result, library),
        lambda: _scenario(number, result, library),
        lambda: _version(number, result),
        lambda: _better_fit(number, result, library),
        lambda: _own_figure(number, result, library),
        lambda: _base(number, result),
        lambda: _average_of(number, result),
        lambda: _odd_sign(number, result, library),
        lambda: _twice(result, library),
        lambda: _qualifier(number, result, source_measure),
    )
    return next((doubt for check in checks if (doubt := check())), None)


# --- what a claim and a label are about ---------------------------------------

_QUALIFIERS = frozenset(
    {"net", "gross", "operating", "total", "current", "average", "adjusted", "diluted", "basic"}
    | {"organic", "pretax"}
)
_PRETAX = re.compile(r"\bbefore\s+(?:income\s+)?tax(?:es)?\b|\bpre-?tax\b", re.I)
_PERIOD_WORDS = frozenset(
    {"fiscal", "ended", "restated", "audited", "unaudited", "reported", "actual", "prior"}
    | {"previous", "current", "note", "half", "day", "year-end", "present"}
)


@lru_cache(maxsize=20_000)
def terms(text: str) -> frozenset[str]:
    """The words that tell one measure from another: "Net sales" is {net, revenue}."""
    text, before_tax = _PRETAX.subn(" pretax ", text.replace("-of-", " of "))
    said = set(re.findall(r"[a-z]+", text.lower()))
    found = words_of(text) | (said & _QUALIFIERS)
    if before_tax:
        found.add("pretax")
    if found >= {"net", "revenue"} and not found & {"income", "cost"}:
        found.discard("net")  # "Net sales" is what people call sales
    return frozenset(found)


def _claim(number: MemoNumber) -> frozenset[str]:
    if number.formula:
        return terms(number.formula)
    return terms(number.claim)


def _before(number: MemoNumber) -> frozenset[str]:
    """The words of the sentence up to the number, for a claim that names nothing."""
    sentence = number.sentence
    end = sentence.find(number.text)
    return terms(sentence[:end] if end > 0 else sentence)


def _fits_better(other: frozenset[str], used: frozenset[str], claim: frozenset[str]) -> bool:
    """Whether a claim names the other label in full, and nothing that only the used one has."""
    named = other if "total" in claim else other - {"total"}
    if not named - {"total", "net"} or not named <= claim or not used & claim <= other:
        return False
    return used - {"total"} != other - {"total"} or ("total" in named - used)


# --- another row, column, section or table ------------------------------------


def _better_fit(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    if number.formula and not words_of(number.formula):
        return None
    claim = _claim(number)
    used = {(place.source, place.row, place.column) for place in result.places}
    names = {terms(place.name) for place in result.places}
    for place in result.places:
        if _OTHERS.match(place.name) and not place.prose and result.is_direct:
            said = f"{number.sentence} {number.heading}"
            if not re.search(r"\b(?:other|others|remaining|rest|remainder)\b", said, re.I):
                return Doubt("wrong_measure", f'the source calls this "{_short(place.name)}".')
        if place in result.places[1:] and _is_total(place) and " / " in result.term.text:
            continue  # "62% of the total": `_base` looks at what a share is divided by
        names_a_row = _names_any(place, claim)
        for other, theirs_is, mine in _rivals(place, library, "total" in claim):
            theirs, own = terms(theirs_is), terms(mine)
            if (other.source, other.row, other.column) in used or theirs in names:
                continue
            if (
                theirs - own <= {"growth", "margin", "income"}
                and place.prose is False
                and (len(result.places) > 1 and theirs - own)
            ):
                continue  # "Revenue growth" is what the calculation gives
            if _is_total(place) and other.column == place.column:
                said = claim if names_a_row else _before(number)
                fits = _names_component(other, own, said, number.claim)
                if fits and not _same_value(place, other):
                    return _better(theirs_is, mine)
                continue
            fits = _fits_better(theirs, own, claim)
            if not fits and not own & claim and not names_a_row:
                fits = _fits_better(theirs, own, _before(number))
            if not fits and not place.prose and result.is_direct:
                # Not one word for the figure used, but some for its neighbour.
                label = f"{place.name} {place.section} {place.heading} {place.title}"
                unnamed = own and not terms(label) & (claim | _before(number))
                fits = bool(unnamed and theirs & claim - _QUALIFIERS - {"cash"})
            if fits and not _same_value(place, other):
                return _better(theirs_is, mine)
    return _another_sentence(number, result, library) or _another_table(number, result, library)


def _another_sentence(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    """The memo says "equipment revenue", and the sentence it points to is about services."""
    if number.formula or not result.is_direct or not result.places[0].prose:
        return None
    place = result.places[0]
    sentences = {o.quote: o for o in _table(place, library) if o.prose and o.quote != place.quote}
    mine = terms(f"{place.section} {place.quote}")
    known = frozenset().union(mine, *map(terms, sentences))
    claim = _claim(number) & known
    if claim <= mine:
        return None
    for quote, other in sentences.items():
        if other.unit.kind is place.unit.kind and claim & mine and claim <= terms(quote):
            return _better(quote, place.quote)
    return None


def _better(theirs: str, mine: str) -> Doubt:
    return Doubt(
        "wrong_measure",
        f'the memo\'s words fit "{_short(theirs)}" better, the source figure is "{_short(mine)}".',
    )


_OTHERS = re.compile(r"\s*(?:all )?others?\b", re.I)


def _is_total(place: Place) -> bool:
    """A row that is only called "Total", so that its table or section says of what."""
    return not place.prose and terms(place.name) == {"total"}


def _names_component(other: Place, own: frozenset[str], claim: frozenset[str], words: str) -> bool:
    """Whether the memo names a part, and not what the whole table adds up.

    In a table of revenues, "revenue" is the total and not "Other revenues".
    """
    named = [
        row
        for row in dict.fromkeys(other.rows)
        if terms(row) - own - {"total"} and terms(row) <= claim and not _OTHERS.match(row)
    ]
    if _OTHERS.match(other.name):
        return terms(other.name) <= claim and re.search(r"\bother\b", words, re.I) is not None
    return named == [other.name]  # "debt and leases" names two parts, so it may mean all


def _names_any(place: Place, claim: frozenset[str]) -> bool:
    return any(terms(row) and terms(row) <= claim for row in place.rows)


def _rivals(place: Place, library: Library, total: bool) -> Iterator[tuple[Place, str, str]]:
    """Figures that differ from this one in one label only: its row, column or section.

    `total` says that the claim is about a total. Then "Total" in a table called "Debt" is a rival.
    """
    for other in _table(place, library):
        if other.row == place.row and other.column == place.column:
            continue
        if place.prose:
            same_kind = other.unit.kind is place.unit.kind
            if other.prose and same_kind and other.row == place.row and terms(place.name):
                yield other, other.name, place.name
        elif other.prose:
            continue
        elif other.column == place.column and other.heading == place.heading:
            if terms(other.name) - {"total"} == terms(place.name) - {"total"}:
                yield other, other.section, place.section
            elif _is_total(place):
                yield other, other.name, f"{place.name} {place.section or place.title}"
            elif terms(place.name):
                whole = f"{other.name} {other.section or other.title}"
                yield other, whole if _is_total(other) and total else other.name, place.name
        elif other.row == place.row and terms(place.heading):
            theirs, mine = read_column(other.heading), read_column(place.heading)
            if is_report(place) and theirs.part == mine.part:
                continue  # `_scenario` and `_version` tell these apart
            yield other, other.heading, place.heading


def _table(place: Place, library: Library) -> Iterable[Place]:
    return library.by_source.get(place.source, ())


def _another_table(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    """The same row in another table, if only that table's title or name fits the claim."""
    claim = terms(f"{number.claim} {number.heading}") | _before(number)
    used = {place.source for place in result.places}
    for place in result.places:
        if place.prose or not terms(place.name) or terms(place.section) & claim:
            continue
        name = terms(place.name)
        own = terms(f"{place.title} {place.source} {place.section}") - name
        for other in library.places():
            if other.source in used or other.prose or other.heading != place.heading:
                continue
            if terms(other.name) != terms(place.name) or _same_value(place, other):
                continue
            theirs = terms(f"{other.title} {other.source} {other.section}") - name
            if (theirs - own) & claim and not (own - theirs) & claim:
                return Doubt(
                    "wrong_scope",
                    f"the memo's words fit the table {other.source} better, the source figure is "
                    f"in {place.source}.",
                )
    return None


def _same_value(one: Place, other: Place) -> bool:
    assert one.cell.value is not None and other.cell.value is not None
    scales = [place.unit.scale or 1 for place in (one, other)]
    values = [one.cell.value * scales[0], other.cell.value * scales[1]]
    decimals = min(one.cell.decimals, other.cell.decimals)
    return abs(values[0] - values[1]) <= Decimal(max(scales)).scaleb(-decimals)


def _short(label: str) -> str:
    label = " ".join(label.split())
    return label if len(label) <= 60 else label[:60].rsplit(" ", 1)[0] + " ..."


def _own_figure(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    """ "Bank debt was $90 million" is not bank debt plus bonds, if there is a row "Bank debt"."""
    term = result.term
    if len(result.places) < 2 or term.kind not in (Kind.AMOUNT, Kind.COUNT) or number.formula:
        return None
    if term.is_change or " / " in term.text or " x " in term.text:
        return None
    claim = _claim(number)
    if claim & {"total", "average"}:
        return None
    first = result.places[0]
    if any(place.column != first.column for place in result.places):
        return None  # two quarters of one row make a half year
    known = frozenset().union(*(terms(place.name) for place in result.places)) & claim
    for other in _table(first, library):
        name = terms(other.name)
        if other.prose or other.column != first.column or not name or other.cell.value is None:
            continue
        value = other.cell.value * (other.unit.scale or 1)
        if name <= claim and known <= name and abs(value) != abs(term.value):
            return Doubt(
                "definition",
                f'the source has its own figure for "{other.name}", {other.cell.digits}, and the '
                "calculation gives something else.",
            )
    return None


def _twice(result: Result, library: Library) -> Doubt | None:
    """Two rows with the same labels and different figures: nothing tells them apart."""
    for place in result.places:
        if place.prose or not words_of(place.name):
            continue
        for other in _table(place, library):
            same = (other.name, other.section, other.column) == (
                place.name,
                place.section,
                place.column,
            )
            if same and other.row != place.row and not _same_value(place, other):
                return Doubt(
                    "ambiguous",
                    f'the source has two rows called "{place.name}", {place.cell.digits} and '
                    f"{other.cell.digits}.",
                )
    return None


def _headless(result: Result) -> Doubt | None:
    """A figure without a readable row name or column heading could be anything."""
    for place in result.places:
        if place.unread:
            return Doubt("definition", f"code cannot tell what this figure is: {place.unread}.")
    return None


def _qualifier(number: MemoNumber, result: Result, source_measure: str) -> Doubt | None:
    """The model's own name for the figure says "operating" and the memo says "net"."""
    ignored = {"total", "average", "current"}
    source = terms(source_measure) & _QUALIFIERS - ignored
    memo = _claim(number) & _QUALIFIERS - ignored
    if not source or not memo or source & memo:
        return None
    if any(memo & terms(place.name) for place in result.places):
        return None  # a calculation has more than one name, and the source has the memo's word
    return Doubt(
        "wrong_measure", f'the model calls the source figure "{_short(source_measure)}" itself.'
    )


# --- periods ------------------------------------------------------------------

_ELSEWHERE = re.compile(
    r"\b(?:(?<!ranged )(?<!ranging )from|compared|versus|vs|prior|previous|earlier|last|year-ago"
    r"|against|than|before)\b",
    re.I,
)
_NEXT_PART = re.compile(r"[;:(\u2014]|\b(?:compared|versus|vs|from|against|than|while|but)\b", re.I)


_FROM_A_DATE = re.compile(r"\bfrom\s+\S*\d[^.;,]*?\s(?:at|as of)\s+[^;,]*", re.I)


_FROM_A_TIME = re.compile(r"\bfrom\s+\S*\d\S*\s+in\s+[^,;.]*", re.I)


def _starts_beside(number: MemoNumber, places: Sequence[Place]) -> bool:
    """Whether "to 4.1%, up from 3.4% in Q2" gives the 3.4 that the same row has for Q2.

    Then Q2 is the time of the 3.4 and not of the 4.1.
    """
    start = re.search(
        r"\bfrom\s+\D{0,3}(\d[\d,]*(?:\.\d+)?)\S*\s+in\s+([^,;.]*)", number.after, re.I
    )
    if start is None or len(places) != 1 or places[0].table is None:
        return False
    said, then = Decimal(start[1].replace(",", "")), period_in(start[2])
    step = Decimal(1).scaleb(-len(start[1].partition(".")[2]))
    place = places[0]
    row = place.table.rows[place.row - 1].cells if place.table else ()
    for heading, cell in zip(place.headings, row, strict=False):
        found = period_in(heading)
        if cell.value is None or not found.is_known or heading == place.heading:
            continue
        if then.is_known and not differ(then, found) and abs(abs(cell.value) - said) <= step / 2:
            return True
    return False


def _memo_period(number: MemoNumber, places: Sequence[Place] = ()) -> Period:
    """The part of a year that the memo speaks of, from the nearest words that name one."""
    if number.formula:
        return Period()
    own = period_in(without_base_part(_quarters_spelled_out(number)))
    if not own.is_known and years_in(number.claim):
        # "$52.6 million in 2024, with $14.7 million in the fourth quarter": the year is its own.
        return period_in(_up_to(number))
    if own.is_known or _ELSEWHERE.search(number.claim):
        return own
    after, sentence = number.after, number.sentence
    if _starts_beside(number, places):
        after, sentence = _FROM_A_TIME.sub(" ", after), _FROM_A_TIME.sub(" ", sentence)
    if number.moved_from is not None and number.moved_from > number.start:
        # "rose to $5 million from $4 million at the end of October": the date is of the 4.
        after, sentence = _FROM_A_DATE.sub(" ", after), _FROM_A_DATE.sub(" ", sentence)
    after, sentence = without_base_part(after), without_base_part(sentence)
    at = sentence.find(number.text)
    if at > 0:  # "up from 3.4% in Q2, and hours reached 8,115": Q2 is not about the hours
        sentence = _FROM_A_TIME.sub(" ", sentence[:at]) + sentence[at:]
    end = _NEXT_PART.search(after)
    texts = [after[: end.start() if end else None], sentence, number.heading]
    if not years_in(number.sentence):
        texts.append(without_base_part(_sentence_before(number)))
    return next((found for text in texts if (found := period_in(text)).is_known), Period())


def _quarters_spelled_out(number: MemoNumber) -> str:
    """The claim, with "from $5 million in the first" as "in the first quarter"."""
    if not re.search(r"\bquarters?\b", number.sentence, re.I):
        return number.claim
    short = r"\b(in the (?:first|second|third|fourth|final))\b(?!\s+(?:\w+\s+)?(?:quarter|half))"
    return re.sub(short, r"\1 quarter", number.claim, flags=re.I)


def _up_to(number: MemoNumber) -> str:
    """The sentence as far as the number's own words go."""
    end = number.sentence.find(number.claim)
    return number.sentence[: end + len(number.claim)] if end >= 0 else number.sentence


def _sentence_before(number: MemoNumber) -> str:
    parts = re.split(r"(?<=[.!?])\s+|\n\s*\n\s*", number.lead)
    return parts[-2] if len(parts) > 1 else ""


def _parts_of_years(number: MemoNumber, result: Result, source_period: str) -> Doubt | None:
    said = _memo_period(number, result.places)
    told = period_in(source_period)
    found = of_result(result)
    if said.is_known and not covers_whole_year(result):
        known = [period for period in found if period.is_known] or [told]
        if all(differ(said, period) for period in known) or (told.is_known and differ(said, told)):
            place = result.places[0]
            words = place.name if place.prose else place.heading or place.name
            return Doubt(
                "wrong_period",
                "the memo is about another part of the year than the source, which says "
                f'"{_short(words or source_period)}".',
            )
    only_year = not (said.quarters or said.halves or said.ends or said.months - {12})
    names_year = bool(years_in(number.sentence) or 12 in said.months or years_in(number.heading))
    around = _up_to(number)
    if not years_in(number.claim):  # "a year earlier", in a memo about the second quarter
        around = f"{number.sentence} {number.heading} {_sentence_before(number)}"
    spoken = period_in(around)
    if doubt := _other_length(number, result, said if said.months else spoken):
        return doubt
    only_year = only_year and not spoken.is_short
    if only_year and names_year and not number.formula and not covers_whole_year(result):
        for place in result.places:
            if part := is_part_of_year(place):
                return Doubt(
                    "wrong_period_length",
                    f"the memo gives only the year, the source figure is for {part}.",
                )
    return None


def _other_length(number: MemoNumber, result: Result, said: Period) -> Doubt | None:
    """A quarter against six months, or against the column for the whole year."""
    if number.formula or not said.months or covers_whole_year(result):
        return None
    for place, found in zip(result.places, of_result(result), strict=False):
        if found.months and not found.months & said.months:
            reason = f'the source figure is for "{_short(place.heading or place.name)}".'
            return Doubt(
                "wrong_period_length", f"the memo is about another length of time, {reason}"
            )
        parts = [period_in(heading).is_short for heading in place.headings]
        named = f"{place.heading} {place.name}" if place.heading else place.name
        whole = bool(years_in(named)) or re.search(
            r"\b(?:total|year|annual)\b", place.heading, re.I
        )
        if said.is_short and result.is_direct and not found.is_known and any(parts) and whole:
            reason = f'"{_short(place.heading or place.name)}" covers the whole year.'
            return Doubt("wrong_period_length", f"the memo is about a part of a year, {reason}")
    return None


_A_YEAR = re.compile(
    r"\b(?:(?:a|per|each|every)\s+year(?!\s+(?:earlier|ago|before|later|on))|annually|yearly"
    r"|annual\s+(?:\w+\s+)?(?:growth|rate|increase|decline)|cagr|compound\w*|annuali[sz]ed)\b",
    re.I,
)
_YEAR_ON_YEAR = re.compile(r"\b(?:year[- ]over[- ]year|year[- ]on[- ]year|yoy|y/y)\b", re.I)
_FROM_QUARTER = re.compile(
    r"\b(?:sequential\w*|quarter[- ]over[- ]quarter|quarter[- ]on[- ]quarter|qoq|q/q"
    r"|(?:previous|prior|preceding|last) quarter|quarter (?:earlier|before))\b",
    re.I,
)
_SPAN = re.compile(
    r"\b(?:over|in|past|last|within|for|during)\s+(?:the\s+)?(?:(?:past|last)\s+)?"
    r"(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)[- ]years?\b",
    re.I,
)
_NUMBERS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def _dates(number: MemoNumber, result: Result) -> Doubt | None:
    """Whether a change goes from the earlier to the later date, over the time the memo says."""
    if len(result.places) != 2 or number.formula:
        return _one_moment(number, result)
    first, second = result.places
    if not result.term.is_change or terms(first.name) != terms(second.name) or first.prose:
        return _one_moment(number, result)
    if result.term.years is not None:
        return None  # `growth_rate` has checked its years itself
    later, earlier = when(first), when(second)
    if later is None or earlier is None or later == earlier:
        return None
    if later < earlier and number.only_size and not result.term.relative:
        later, earlier = earlier, later  # "changed by $37 million" is true either way
    if later < earlier:
        return Doubt("definition", "the calculation takes the later figure from the earlier one.")
    months = (later[0] - earlier[0]) * 12 + later[1] - earlier[1]
    text = f"{number.claim} {number.after}"
    if _A_YEAR.search(text) and months > 12:
        return Doubt(
            "definition", "the memo gives growth per year, the calculation gives all of it."
        )
    if (stated := _between_years(f"{number.claim} {number.after}")) and stated != {
        earlier[0],
        later[0],
    }:
        return Doubt(
            "wrong_period",
            f"the memo is about {min(stated)} to {max(stated)}, the calculation about "
            f"{earlier[0]} to {later[0]}.",
        )
    # The words behind the number come first: "10.6% from a year earlier and 3.0% from Q2".
    behind = re.split(r"\d", re.sub(r"\b(?:19|20)\d\d\b", "", number.after))[0]
    text = behind if _says_since_when(behind) else text
    if spans(number, text, earlier, months):
        return None
    start = f"{second.heading or second.name}".strip()
    return Doubt(
        "wrong_period_length",
        f'the calculation starts at "{_short(start)}", the memo does not say so.',
    )


_TWO_YEARS = re.compile(
    r"\b((?:19|20)\d\d)\s*(?:to|through|until|versus|vs\.?|over|-|\u2013)\s*(?:FY\s?)?((?:19|20)\d\d)\b",
    re.I,
)


def _between_years(text: str) -> set[int]:
    """The two years of "2013 to 2015" or "2014 vs 2013", if the text has one such pair."""
    pairs = {frozenset(map(int, match.groups())) for match in _TWO_YEARS.finditer(text)}
    return set(pairs.pop()) if len(pairs) == 1 else set()


_SINCE_YEAR = re.compile(
    r"\b(?:above|below|over|than|from|since|versus|vs\.?|compared (?:with|to))\s+(?:in\s+)?"
    r"((?:19|20)\d\d)\b",
    re.I,
)
_AT_START = re.compile(r"\b(?:start|beginning|opening)\b", re.I)


def _says_since_when(text: str) -> bool:
    known = (_SPAN, _YEAR_ON_YEAR, _FROM_QUARTER)
    return years_back(text) is not None or any(pattern.search(text) for pattern in known)


def spans(number: MemoNumber, text: str, start: tuple[int, int], months: int) -> bool:
    """Whether the memo's words allow a change over so many months."""
    if match := _SPAN.search(text):
        word = match[1].lower()
        stated = _NUMBERS.index(word) + 2 if word in _NUMBERS else int(word)
        if stated > 1:
            return months == stated * 12
    if back := years_back(text):
        return months == back * 12
    if _YEAR_ON_YEAR.search(text):
        return months == 12
    if _FROM_QUARTER.search(text):
        return months == 3
    if (base := _SINCE_YEAR.search(text)) and int(base[1]) != start[0]:
        return False  # "9.5% above 2014" is not measured from 2013
    if months == 12:
        return True
    named = years_in(f"{number.sentence} {number.heading}")
    if start[1] == 12 and _AT_START.search(number.sentence):
        named |= {year - 1 for year in named}  # the start of 2011 is the end of 2010
    if start[0] in named and months > 12:
        return True
    if months == 11 and _AT_START.search(number.sentence):
        return True  # "Balance at January 1" and "Balance at December 31"
    if months < 12:  # a part of a year, which the memo must name
        said = period_in(f"{number.sentence} {number.heading}")
        return said.is_known and 12 not in said.months
    return False


_START_OF = re.compile(r"\b(?:start|beginning) of (?:fiscal )?((?:19|20)\d\d)\b", re.I)


def _at_start(number: MemoNumber, result: Result) -> Doubt | None:
    """ "At the start of 2011" is the end of 2010, if the table has that column."""
    match = _START_OF.search(number.claim)
    if not match or not result.is_direct:
        return None
    place, year = result.places[0], int(match[1])
    period = of_place(place)
    if place.prose or years_in(place.heading) != {year} or period.ends == {1} or period.is_short:
        return None
    if not any(years_in(heading) == {year - 1} for heading in place.headings):
        return None
    return Doubt(
        "wrong_period",
        f"the memo is about the start of {year}, the source figure is for {year}.",
    )


def _one_moment(number: MemoNumber, result: Result) -> Doubt | None:
    """Different rows in one calculation should be for the same year."""
    rows: dict[str, set[int]] = {}
    for place in result.places:
        if place.prose:
            return None
        rows.setdefault(place.name, set()).update(years_in(place.heading))
    years = list(rows.values())
    if len(rows) < 2 or not all(years) or set.intersection(*years):
        return None
    named = years_in(f"{number.sentence} {number.heading} {number.formula}")
    if set().union(*years) <= named:
        return None
    return Doubt("wrong_period", "the calculation uses figures of different years.")


def _nearest_year(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    """The memo speaks of 2024, the source has this row for 2024, and the model points to 2023.

    If the memo names no year at all, it means the latest one.
    """
    if number.formula or years_in(number.claim) or number.listed_year:
        return None
    if _ELSEWHERE.search(number.claim) or years_back(_up_to(number)):
        return None
    near = plain_years(number.sentence)
    if not near:
        for sentence in reversed(re.split(r"(?<=[.!?])\s+|\n\s*\n\s*|\n(?=#)", number.lead)):
            if years_in(sentence):
                near = plain_years(sentence)  # not the 2023 in "up from $412.6 million in 2023"
                break
        near = near or years_in(number.heading)
    if len(near) > 1 or (not near and years_in(f"{number.sentence} {number.lead}")):
        return None
    used = {at for place in result.places if (at := when(place))}
    if not used or near & {year for year, _ in used}:
        return None
    for place in result.places:
        for other in _table(place, library):
            same_row = other.row == place.row if terms(place.name) else other.column == place.column
            at = when(other) if same_row and not other.prose else None
            if at is None or of_place(other).months != of_place(place).months:
                continue
            if read_column(other.heading).year_to_date != read_column(place.heading).year_to_date:
                continue
            if at[0] in near or (not near and at > max(used)):
                shown = " and ".join(str(year) for year in sorted({year for year, _ in used}))
                about = f"about {next(iter(near))}" if near else "without a year"
                return Doubt(
                    "wrong_period", f"the memo is {about}, the source figure is for {shown}."
                )
    return None


_PLANNED = (
    r"budget(?:ed|s)?|forecast(?:ed|s)?|projected|projections?|target(?:ed|s)?|guidance|outlook"
    r"|planned|plan"
)
# In a label, "plan" is mostly a name: "Pension plan", "Equity compensation plan information".
_PLANNED_LABEL = (
    r"budget(?:ed|s)?|forecast(?:ed)?|projected(?!\s+benefit)|projections?|guidance|outlook"
    r"|target(?:ed|s)?(?!\s+(?:date|allocation|range))|planned"
    r"|expect(?:ed|s)?(?!\s+(?:life|term|return|volatility|dividend|credit|benefit|lives))"
    r"|plan (?:for (?:19|20)\d\d|calls for|called for)"
    r"|(?:business|annual|operating|financial|long-range) plan(?! (?:assets|of))"
    r"|(?<!\w )plan(?=\W*(?:(?:FY\s?)?(?:19|20)?\d\d)?\W*(?:$|\|))"
)
_FIRST_REPORTED = (
    r"as (?:first|originally|previously|initially)"
    r" (?:reported|stated)|before restatement|preliminary"
)
_SCENARIOS = {
    "a plan or budget": (_PLANNED, _PLANNED_LABEL),
    "a figure as first reported": (_FIRST_REPORTED, _FIRST_REPORTED),
}
_MEASURED_AGAINST = re.compile(
    r"\b(?:below|above|against|than|short of|versus|vs|compared|missed|beat|exceed\w*|ahead of"
    r"|behind|under|over|on)\b",
    re.I,
)


_ON_PLAN = re.compile(
    r"\b(?:on|in line with|over|under|above|below|ahead of|behind|missed|beat|short of|against)"
    r"\s+(?:the\s+)?(?:budget|plan)\b"
    r"(?!\s+(?:of|was|is)\b)",
    re.I,
)


def _scenario(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    # "Revenue was $440 million, short of the plan": the plan is another figure.
    before = number.sentence[: max(0, number.sentence.find(number.text))]
    memo = f"{number.claim} {number.heading}"
    if not _MEASURED_AGAINST.search(before):
        memo = f"{before} {memo}"
    for name, (pattern, pattern_in_label) in _SCENARIOS.items():
        words = re.compile(rf"\b(?:{pattern})\b", re.I)
        marked = re.compile(rf"(?<![\w-])(?:{pattern_in_label})(?![\w-])", re.I)
        for place in result.places:
            # In a sentence, only the words next to the figure are about it.
            parts = (place.name,) if place.prose else (place.section, place.name, place.heading)
            if read_column(place.heading).version is Version.VARIANCE and not place.prose:
                parts = parts[
                    :2
                ]  # "Difference to budget" is no budget; `_version` asks for its words
            label = " | ".join(parts)
            if name == "a plan or budget" and not place.prose and is_report(place):
                planned = read_column(place.heading).version is Version.PLAN  # "Oct Plan"
                label = f"{label} | budget" if planned else label
            own_table = name == "a plan or budget" and _is_from_plan_table(place, library)
            own_table = own_table and not _says_distance_from_plan(number, result)
            label = f"{label} | budget" if own_table else label
            compared = result.is_direct and (is_report(place) or own_table)
            said = _ON_PLAN.sub(" ", memo) if compared else memo  # "missed plan"
            if marked.search(label) and not words.search(said):
                return Doubt("wrong_measure", f"the source gives {name}, the memo does not say so.")
            actual = re.search(r"\bactuals?\b", place.heading, re.I)
            claim = _ON_PLAN.sub(" ", number.claim)  # "Rent was on budget at $96,000"
            if actual and words.search(claim) and not marked.search(label):
                return Doubt("wrong_measure", f"the memo gives {name}, the source an actual one.")
    return None


def _is_from_plan_table(place: Place, library: Library) -> bool:
    """Whether its table is the plan for another table that has the same rows and columns."""
    return is_plan_table(place) and any(
        same_figure(place, other) and not is_plan_table(other) for other in library.places()
    )


def _says_distance_from_plan(number: MemoNumber, result: Result) -> bool:
    """Whether "Payroll was 7 over" is a figure less its plan, and nothing names another base."""
    if not result.term.is_change or len({place.source for place in result.places}) != 2:
        return False
    first, *others = result.places
    if not all(same_figure(first, other) for other in others if other.source != first.source):
        return False
    return not re.search(rf"{_LAST_YEAR}|\b(?:last|previous|prior)\b", number.claim, re.I)


_LAST_YEAR = r"(?:last|prior|previous) year(?:'s)?|(?:a|the) year (?:earlier|ago|before)|\b[lp]y\b"
_IN_MONTH = re.compile(
    r"\b(?:(?:in|for|during) the month|this month|month(?:'s|ly)|jan(?:uary)?|feb(?:ruary)?"
    r"|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?"
    r"|dec(?:ember)?)\b|\bMay\b",
    re.I,
)


def _version(number: MemoNumber, result: Result) -> Doubt | None:
    """A variance, last year's figure or a year to date that the memo does not call one."""
    near = f"{number.claim} {' '.join(number.labels)}"
    around = f"{number.sentence} {number.heading}"
    for place in result.places:
        if place.prose:
            continue
        column = read_column(place.heading)
        if any(read_column(heading).year_to_date for heading in place.headings):
            said_so = _says_year_to_date(number)
            if column.year_to_date and not said_so:
                return Doubt("wrong_period_length", "the source figure is for the year to date.")
            if said_so and not column.year_to_date:
                return Doubt(
                    "wrong_period_length", "the memo gives the year to date, the source does not."
                )
        if not is_report(place):
            continue
        if column.version is Version.VARIANCE and not says_variance(near):
            return Doubt("wrong_measure", "the source gives a variance, the memo does not say so.")
        if column.version is Version.VARIANCE:
            against = re.search(r"\b(?:last|prior|previous) year|\b[lp]y\b", place.heading, re.I)
            said = re.search(_LAST_YEAR, near, re.I)
            if bool(against) != bool(said):
                kind = "last year" if against else "the budget"
                return Doubt("wrong_measure", f"the source gives a variance against {kind}.")
        if column.version is Version.BEFORE:
            said = re.search(rf"{_LAST_YEAR}|year[- ](?:on|over)[- ]year|\byoy\b", around, re.I)
            if not said:
                return Doubt("wrong_period", "the source gives last year's figure.")
        elif result.is_direct and re.match(rf"\W*(?:{_LAST_YEAR})", number.after, re.I):
            before = any(read_column(h).version is Version.BEFORE for h in place.headings)
            if before and column.version is not Version.VARIANCE:
                return Doubt("wrong_period", "the memo gives last year's figure.")
    return None


def _says_year_to_date(number: MemoNumber) -> bool:
    """By the nearest words that name a period: just after the number, or else before it."""
    if number.labels:
        return says_year_to_date(f"{' '.join(number.labels)} {number.row} {number.heading}")
    behind = without_base_part(number.claim.partition(number.text)[2])
    if says_year_to_date(behind) or _IN_MONTH.search(behind):
        return says_year_to_date(behind)
    before = without_base_part(number.sentence[: max(0, number.sentence.find(number.text))])
    pieces = re.split(rf"(?={_IN_MONTH.pattern})", before, flags=re.I)
    if says_year_to_date(before) or len(pieces) > 1:
        return says_year_to_date(pieces[-1] or "")
    # "Year to date the picture is healthier. Revenue is ...": it holds for the paragraph.
    paragraph = re.split(r"\n\s*\n", number.lead)[-1]
    for sentence in reversed(re.split(r"(?<=[.!?])\s+", paragraph)):
        if says_year_to_date(sentence) or _IN_MONTH.search(without_base_part(sentence)):
            return says_year_to_date(sentence)
    return says_year_to_date(number.heading)


# --- a change, a level or a share ---------------------------------------------

_MOVES = "|".join(DIRECTIONS[key] for key in (Direction.UP, Direction.DOWN))
_ANY_MOVE = "|".join(DIRECTIONS.values())
_HEDGED = r"(?:(?:by|about|around|roughly|nearly|almost|some|over|more than|less than|an?|the)\s+)"
_MOVED_BY = re.compile(
    rf"(?<!made )(?<!make )(?<!makes )(?<!making )\b(?:{_MOVES}|{DIRECTIONS[Direction.BETTER]})\s+"
    rf"{_HEDGED}{{0,3}}[($]*$|\b(?:increase|decrease|decline|rise|drop)\s+of\s+{_HEDGED}{{0,3}}[($]*$",
    re.I,
)
_MOVE_AFTER = re.compile(
    r"\s*(?:(?!of|in|on|to|and|from|as|while|with|for|by)[\w-]+\s+){0,2}"
    r"(?:increase|decrease|decline|growth|rise|drop|fall(?! due)|higher|lower)\b",
    re.I,
)
# A row that is itself a movement: "Repayment of debt" is by how much the debt fell.
_FLOW = re.compile(
    rf"\b(?:{_ANY_MOVE}|growth|change|movement|variance|var|delta|fav|difference|repay\w*|payments?|proceeds|purchases?"
    r"|repurchases?|provisions?|charges?|write\w*|savings?|additions?|issu\w*|borrowings?"
    r"|impairments?|effects?|impact|currency|acquisitions?|divest\w*|disposals?|settle\w*"
    r"|amorti[sz]ation|depreciation|accretion|releases?|reversals?|transfers?)\b",
    re.I,
)
_SAYS_CHANGE = re.compile(
    rf"\b(?:{_ANY_MOVE}|difference|gap|spread|swing|variance|add(?:s|ed)|additional|extra|more|less"
    r"|total return|returned"
    r"|fewer|than|between|ahead|behind|short|over|under|repaid|expansion|contraction|delta|net)\b|[+\u0394]",
    re.I,
)
_FROM_PLAN = re.compile(
    r"\s*(?:below|above|off)\s+(?:the\s+|our\s+)?"
    r"(?:budget|plan|forecast|target|(?:last|prior) year)\b",
    re.I,
)
_STATED = re.compile(r"\b(?:was|were|is|are|totall?ed|came to|amounted to|stood at)\b", re.I)


def _kind(number: MemoNumber, result: Result) -> Doubt | None:
    """A change needs a change, a level a level, and a share a share."""
    if number.formula or number.in_working or (number.is_level and result.is_direct):
        return None
    before = number.lead
    moved = bool(_MOVED_BY.search(before)) and not number.labels
    moved = moved or (not number.labels and _MOVE_AFTER.match(number.after) is not None)
    labels = " ".join(
        place.name if place.prose else f"{place.section} {place.name} {place.heading}"
        for place in result.places
    )
    if moved and not result.term.is_change and not _FLOW.search(labels):
        return Doubt("definition", "the memo gives a change, the source figure is not one.")
    share = number.unit.kind in PERCENT_KINDS and re.match(
        r"\s*of\s+(?!growth|the (?:growth|increase|decline|rise|change))", number.after, re.I
    )
    stated_move = result.is_direct and result.places[0].prose and result.places[0].direction
    if share and (result.term.is_change or stated_move in (Direction.UP, Direction.DOWN)):
        return Doubt("definition", "the memo gives a share, the source gives a change.")
    if result.term.is_change and result.term.years is None and result.is_movement:
        near = number.claim
        if not _STATED.search(near):
            near = f"{number.sentence} {number.heading}"
        silent = number.direction is None and not number.is_level
        silent = silent and not _FROM_PLAN.match(number.after)
        if silent and not _SAYS_CHANGE.search(near) and not _compares_columns(number, result):
            return Doubt("definition", "the calculation gives a change, the memo a level.")
    return None


def _compares_columns(number: MemoNumber, result: Result) -> bool:
    """Whether a difference is between two measures: fair value less carrying value.

    Not if the memo gives it the name of one of the two.
    """
    if any(period_in(p.heading).is_known or years_in(p.heading) for p in result.places):
        return False
    names = [set(re.findall(r"[a-z]{3,}", place.heading.lower())) for place in result.places]
    said = set(re.findall(r"[a-z]{3,}", number.claim.lower()))
    return len(names) == 2 and all(names) and not any(name <= said for name in names)


_MOVED_TO = re.compile(
    rf"\b(?P<move>{_MOVES})\s+(?:(?![.;:])\S+\s+){{0,6}}?to\s+{_HEDGED}{{0,3}}[($]*$", re.I
)
_DOWN = re.compile(rf"(?:{DIRECTIONS[Direction.DOWN]})", re.I)


def _moves(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    """ "Fell to $431 million", although the year before was lower."""
    if number.clash:
        return Doubt("wrong_direction", number.clash)
    match = _MOVED_TO.search(number.lead[-200:])
    if not match or not result.is_direct or number.is_paired:
        return None
    place = result.places[0]
    now = when(place)
    if place.prose or now is None:
        return None
    before: tuple[tuple[int, int], Place] | None = None
    for other in _table(place, library):
        same = other.row == place.row if terms(place.name) else other.column == place.column
        at = when(other) if same and not other.prose else None
        if at and at < now and at[1] == now[1] and (before is None or at > before[0]):
            before = (at, other)
    if before is None:
        return None
    down = _DOWN.fullmatch(match["move"]) is not None
    old, new = before[1].cell.value, place.cell.value
    assert old is not None and new is not None
    if old * new <= 0:
        return None
    if abs(new) == abs(old) or (abs(new) < abs(old)) != down:
        return Doubt(
            "wrong_direction",
            f'the memo says "{match["move"]}", but the figure before it was '
            f"{before[1].cell.digits}.",
        )
    return None


_NOT = re.compile(
    r"(?:\b(?:not|never|failed to|fails? to|unable to|short of)|n't)\s+(?!only\b)"
    r"(?!(?:the\s+)?(?:budget|plan|target|forecast)\b)(?:[a-z]+\s+){0,2}"
    r"[($\u20ac\u00a3]*$",
    re.I,
)


_OTHER_THAN = re.compile(
    r"\b(?:other than|excluding|except(?: for)?|apart from|without)\s+([^,.;]*?)"
    r"\s+(?:was|were|is|are)\b",
    re.I,
)


def _left_aside(number: MemoNumber, result: Result) -> Doubt | None:
    """ "Expenses other than cost of sales" are not the cost of sales."""
    aside = _OTHER_THAN.search(number.claim)
    for place in result.places if aside else ():
        if terms(place.name) and terms(place.name) <= terms(aside[1]):
            return Doubt("wrong_measure", f'the memo leaves "{_short(place.name)}" out.')
    return None


def _negated(number: MemoNumber) -> Doubt | None:
    if number.hedge is None and _NOT.search(number.lead[-80:]):
        return Doubt("definition", "the memo says that the figure is not this.")
    return None


_OF_WHAT = [
    re.compile(r"\s*of\s+(?P<base>[^,;.()]{3,60})", re.I),  # after the number
    re.compile(
        r"\b(?:divided by|relative to|returns? on|as an? (?:share|percentage|percent|proportion)"
        r" of)\s+(?P<base>[^,;.()\d]{3,60})",
        re.I,
    ),  # anywhere in the claim
]
_BASE_END = re.compile(
    r"\b(?:in|for|at|during|from|to|and|or|while|was|were|is|are|as|on|by|with|that|which|due)\b",
    re.I,
)


def _base(number: MemoNumber, result: Result) -> Doubt | None:
    """ "12% of total costs" must be divided by costs."""
    term = result.term
    if term.is_change or len(result.places) < 2 or " / " not in term.text or number.formula:
        return None
    if number.unit.kind not in PERCENT_KINDS:
        return None
    found = _OF_WHAT[0].match(number.after) or _OF_WHAT[1].search(number.sentence)
    if not found:
        return None
    end = _BASE_END.search(found["base"])
    base = words_of(found["base"][: end.start() if end else None]) - {"company", "group", "whole"}
    under = result.places[1:]
    labels = [
        words_of(f"{p.name} {p.section} {p.heading} {p.title} {p.quote} {p.source}") for p in under
    ]
    named = any(words_of(place.name) for place in under)
    if not base or not named or any(base & label for label in labels):
        return None
    return Doubt(
        "definition",
        f'the memo gives a share of "{" ".join(found["base"].split())}", the calculation divides '
        f'by "{_short(under[-1].name)}".',
    )


_YEAR_RANGE = re.compile(r"\b((?:19|20)\d\d)\s*(?:to|through|-|\u2013|until)\s*((?:19|20)\d\d)\b")


def _average_of(number: MemoNumber, result: Result) -> Doubt | None:
    """An average for 2022 to 2024 needs all three years."""
    if not re.search(r"\baverag", number.claim, re.I) or " / " not in result.term.text:
        return None
    years = _YEAR_RANGE.search(number.sentence)
    used = {at[0] for place in result.places if (at := when(place))}
    if not years or not used or result.term.is_change or result.term.years:
        return None
    wanted = set(range(int(years[1]), int(years[2]) + 1))
    if wanted == used:
        return None
    return Doubt("definition", "the average does not cover all the years that the memo names.")


def _odd_sign(number: MemoNumber, result: Result, library: Library) -> Doubt | None:
    """A tax expense of (5.0) next to one of 4.0 is a tax benefit."""
    if not result.is_direct:
        return None
    place = result.places[0]
    if is_report(place) and read_column(place.heading).version is Version.VARIANCE:
        return None
    value = place.cell.value or Decimal(0)
    if value >= 0 or place.prose or not is_cost(place) or number.value is None or number.value < 0:
        return None
    if re.search(r"\b(?:benefits?|credits?|refunds?)\b", number.claim, re.I):
        return None
    row = [o.cell.value for o in _table(place, library) if o.row == place.row and o.cell.value]
    if any(other > 0 for other in row):
        return Doubt(
            "sign", "the source shows this cost as negative and the same row in another column not."
        )
    return None
