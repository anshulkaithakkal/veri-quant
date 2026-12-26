"""Doubts about whether the memo and the source describe the same thing.

A number can be in the source and still be wrong in the memo: the right digits under the wrong
name or period. The model judges that. These checks are a backstop for the plain cases,
and they can only take "proven" away, never give it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from veriquant.calculate import Result
from veriquant.memo import MemoNumber
from veriquant.source import Place
from veriquant.units import Kind


@dataclass(frozen=True)
class Doubt:
    code: str
    reason: str


# Words that change what a measure means. If one side has one and the other does not, a
# person must look.
_QUALIFIERS = {
    "adjusted": r"adjusted|adj\.?|non-?gaap|underlying|normali[sz]ed",
    "average": r"averaged?|avg\.?",
    "organic": r"organic(?:ally)?|constant[- ]currency|like-for-like|comparable|same-store",
    "pro forma": r"pro[- ]forma",
    "diluted": r"diluted",
    "basic": r"basic",
    "gross": r"gross",
    "operating": r"operating",
    "continuing": r"continuing",
    "recurring": r"(?:non-?)?recurring",
}
# In the source's label, these matter even if the memo is silent about them. The others are often
# left out in good faith: "EPS" for "diluted EPS".
_MUST_BE_SAID = ("adjusted", "average", "organic", "pro forma", "gross")
_YEAR_END = r"year-?end|period-?end|end of (?:the )?(?:year|period)|at (?:year|period) end|closing"
_TIMES = r"thereafter|later|beyond|after|before|within|less than|more than|due|current|prior"
_WHOLE = r"total|consolidated|company|group"

_SAME = {
    "revenue": "revenue sales turnover",
    "income": "income profit earnings loss margin eps",
    "cost": "cost expense spending spend",
    "staff": "staff employee headcount people workforce worker",
    "store": "store shop outlet",
    "dividend": "dividend payout",
    "tax": "tax taxes",
    "equity": "equity shareholder stockholder",
    "share": "share per-share eps",
    "repurchase": "repurchase bought buyback repurchased",
    "cash": "cash liquidity",
    "debt": "debt borrowing borrowings",
}
_COMMON_WORDS = """
the and for from with was were are has had have its our this that than total net year years month
months quarter quarters week weeks ended end million millions billion billions thousand thousands
usd eur gbp about over under more less rose fell grew increased decreased increase decrease change
percent percentage points compared versus which while other all per date fiscal full first second
third fourth nearly almost reached stood out not average averaged adjusted diluted basic organic
amount amounts balance balances value values mean overall aggregate subtotal sum item items high low
january february march april june july august september october november december
"""
_COMMON = frozenset(_COMMON_WORDS.split())

_LENGTHS = {
    "a quarter": r"three months|3 months|quarter(?:ly|s)?|q[1-4]|[1-4]q(?:\d\d)?",
    "six months": r"six months|6 months|half[- ]year|first half|second half|h[12]|[12]h",
    "nine months": r"nine months|9 months",
    "a year": r"years? ended|year ending|twelve months|12 months|full[- ]year|annual(?:ly)?"
    r"|for the year|fy ?\d*|fiscal(?: year)? (?:19|20)\d\d",
}
# "a quarter of its revenue" is a share, "the first quarter of the year" is not.
_FRACTION = re.compile(
    r"\b(?:a|one|three|nearly|about|almost)[ -]quarters?[ ]+of\b(?!\s+(?:fiscal\s+)?(?:19|20)\d\d)",
    re.I,
)
_ELSEWHERE = re.compile(
    r"\b(?:from|compared|versus|vs|prior|previous|earlier|last|year-ago|against|than)\b", re.I
)


def doubt_about(number: MemoNumber, result: Result) -> Doubt | None:
    """The first plain sign that the memo describes something else, or None."""
    for check in (_periods, _lengths, _scope, _part, _names, _qualifiers):
        if doubt := check(number, result):
            return doubt
    return None


def _has(pattern: str, text: str) -> bool:
    return re.search(rf"(?<![\w-])(?:{pattern})(?![\w-])", text, re.I) is not None


def years_in(text: str) -> set[int]:
    full = {int(year) for year in re.findall(r"(?<![\d.,$])((?:19|20)\d\d)(?!\d|[.,]\d)", text)}
    short = re.findall(
        r"(?:\bFY ?'?|'|\b[1-4]Q ?'?|\bQ[1-4] ?'|\bH[12] ?'|\b[12]H ?'?)(\d\d)\b", text
    )
    return full | {2000 + int(year) for year in short}


def _label(place: Place) -> str:
    """What names this one figure. Prose has only the words around it."""
    return f"{place.section} {place.name} {place.heading}"


# "due after 2012" and "through 2012" give a limit, not the period of the figure.
_LIMIT = re.compile(
    r"\b(?:after|beyond|through|until|since)\s+(?:\w+\s+){0,2}(?:19|20)\d\d\b", re.I
)
_AFTER_YEAR = re.compile(r"\b(?:after|beyond)\s+(?:\w+\s+){0,2}((?:19|20)\d\d)\b", re.I)
_NEXT_PART = re.compile(
    r"[,;:(\u2014]|\b(?:up|down|compared|versus|vs|from|on|against|than|while|but|which)\b", re.I
)
_AS_OF = re.compile(r"\b(?:as of|at|due|matur\w*|payments?|commitments?|obligations?)\b", re.I)


def _sentences(text: str) -> list[str]:
    """The sentences before a number, headings included. The last one may be empty."""
    text = re.sub(r"(?m)^(#.*)$", r"\n\n\1\n\n", text)
    return re.split(r"(?<=[.!?])\s+|\n\s*\n\s*", text)


def _said_years(number: MemoNumber) -> set[int]:
    """The years the memo gives for this number. Empty if it does not say, or only by contrast."""
    claim = _LIMIT.sub(" ", number.claim)
    if said := years_in(claim):
        return said
    if _ELSEWHERE.search(claim):
        return set()  # "from $412.6 million": some earlier period, which the model must judge
    end = _NEXT_PART.search(number.after)
    if said := years_in(_LIMIT.sub(" ", number.after[: end.start() if end else None])):
        return said
    # The nearest year before it, except in a comparison: "up from $5 million in 2023. Costs were".
    # In its own sentence that is one year, in an earlier sentence any year of that sentence.
    sentences = _sentences(number.lead)
    for index, sentence in enumerate(reversed(sentences)):
        parts = [part for part in re.split(r"[,;:()\u2014]", sentence) if years_in(part)]
        plain_parts = [part for part in parts if not _ELSEWHERE.search(part)]
        plain_parts = [part for part in plain_parts if years_in(_LIMIT.sub(" ", part))]
        if plain_parts and index == 0:
            return years_in(plain_parts[-1])
        if plain_parts:
            return set().union(*(years_in(part) for part in plain_parts))
    return years_in(number.heading)


def _periods(number: MemoNumber, result: Result) -> Doubt | None:
    said = _said_years(number)
    found: set[int] = set()
    for place in result.places:
        own = years_in(place.heading) or years_in(place.name) or years_in(place.quote)
        columns = set().union(*(years_in(heading) for heading in place.headings))
        # Payments due in 2008 to 2012, in a table as of 2007, belong to 2007 as well.
        if not said & columns and _AS_OF.search(place.title):
            own = own | years_in(place.title)
        found |= own
    after = _AFTER_YEAR.search(number.claim)
    if after and found and result.is_direct and max(found) <= int(after[1]):
        return Doubt(
            "wrong_period", f"the memo is about after {after[1]}, the source figure is not."
        )
    if not said or not found or said & found:
        return None
    return Doubt(
        "wrong_period",
        f"the memo is about {_list(said)}, the source figure is for {_list(found)}.",
    )


def _list(years: set[int]) -> str:
    return " and ".join(str(year) for year in sorted(years))


def _lengths(number: MemoNumber, result: Result) -> Doubt | None:
    def lengths(text: str) -> set[str]:
        text = _FRACTION.sub(" ", text)
        return {name for name, pattern in _LENGTHS.items() if _has(pattern, text)}

    said = lengths(number.claim) or lengths(number.sentence)
    found = set()
    for place in result.places:
        # Prose first says it next to the figure, a table in the heading and then the title.
        texts = (place.heading, place.name, place.quote, place.title)
        found |= next((names for text in texts if (names := lengths(text))), set())
    if not said or not found or said & found:
        return None
    memo, source = " and ".join(sorted(said)), " and ".join(sorted(found))
    return Doubt("wrong_period_length", f"the memo is about {memo}, the source covers {source}.")


# Words in the source's label that say what is in a figure and what is not.
_SCOPE = {
    "other": r"others?",
    "including": r"includ(?:es?|ing|ed)",
    "excluding": r"exclud(?:es?|ing|ed)|except(?: for)?|without",
    "total of": r"total of",
    "combined": r"combined|together",
    "several": r"several|various|multiple|numerous",
    "certain": r"certain",
    "approximately all": r"(?:approximately|substantially|nearly|almost) all|most of|majority",
    "net of": r"net of|net",
    "before": r"before|pre-?\w*",
    "only": r"only|solely",
}
_WHOLE_OR_SINGLE = re.compile(
    r"\b(?:single|one(?!\s+(?:years?|quarters?|months?|weeks?|percent|time)\b)|only|sole(?:ly)?|alone"
    r"|largest|biggest|smallest|all|entire(?:ly)?|each|every|whole|individual)\b",
    re.I,
)


def _own_words(place: Place) -> tuple[str, str]:
    """The label of a figure, or the sentence it stands in, and its footnote."""
    return (place.quote if place.prose else _label(place), place.note)


def left_out(number: MemoNumber, result: Result) -> tuple[str, str] | None:
    """A word that limits or widens the source's figure and that the memo leaves out."""
    memo = f"{number.sentence} {number.heading}"
    for words in (words for place in result.places for words in _own_words(place)):
        for name, pattern in _SCOPE.items():
            # "Other income" is a name, "Dover and other sites" is Dover and more.
            in_source = r"(?:and|or|,|&|plus) (?:\w+ )?others?" if name == "other" else pattern
            in_source = "net of" if name == "net of" else in_source
            in_source = "before" if name == "before" else in_source
            if re.search(rf"(?<!\w)(?:{in_source})(?!\w)", words, re.I) and not _has(pattern, memo):
                return name, " ".join(words.split())
    return None


def _scope(number: MemoNumber, result: Result) -> Doubt | None:
    """ "The single largest lease" is not "Dover site and other locations"."""
    if not _WHOLE_OR_SINGLE.search(number.sentence):
        return None
    if not (found := left_out(number, result)):
        return None
    name, words = found
    return Doubt("wrong_scope", f'the source says "{words}", the memo leaves out "{name}".')


def _part(number: MemoNumber, result: Result) -> Doubt | None:
    """A column for one part, next to a column for the whole, that the memo does not name."""
    memo = f"{number.sentence} {number.heading} {_sentence_before(number)}"
    for place in result.places:
        others = [heading for heading in place.headings if heading != place.heading]
        if not any(re.match(rf"\s*(?:{_WHOLE})\b", heading, re.I) for heading in others):
            continue
        if re.search(rf"\b(?:{_WHOLE}|{_TIMES})\b", place.heading, re.I):
            continue
        if not words_of(place.heading):
            continue
        if not is_named(place.heading, memo):
            return Doubt(
                "wrong_scope", f'the source gives it for "{place.heading}", not for the whole.'
            )
    return None


def _qualifiers(number: MemoNumber, result: Result) -> Doubt | None:
    everything = " ".join(place.description for place in result.places)
    # Checked against the words next to the number, because a sentence may cover two measures.
    for name, pattern in _QUALIFIERS.items():
        if _has(pattern, number.claim) and not _has(pattern, everything):
            if name == "average" and " + " in result.term.text:
                continue  # an average the calculation makes
            return Doubt("wrong_measure", f'the memo says "{name}", the source does not.')
    around = f"{number.sentence} {number.heading}"
    for name in _MUST_BE_SAID:
        pattern = _QUALIFIERS[name]
        places = [place for place in result.places if name != "average" or _level(place)]
        titles = " ".join(f"{_label(p)} {p.title if name == 'average' else ''}" for p in places)
        if _has(pattern, titles) and not _has(pattern, around):
            return Doubt("wrong_measure", f'the source says "{name}", the memo does not.')
    return _net(around, result)


def _level(place: Place) -> bool:
    """Whether an average of this figure is something else than the figure.

    An average balance is not the balance at the end of the year. Prices and rates over a period
    are averages by nature, unless the table also has the one at the end.
    """
    if place.unit.kind in (Kind.PER_SHARE, Kind.PERCENT, Kind.PERCENT_UNSTATED, Kind.RATIO):
        return any(_has(_YEAR_END, name) for name in (*place.rows, *place.headings))
    return True


def _net(memo: str, result: Result) -> Doubt | None:
    """ "Net debt" and "Debt" matter if the table has both. "Net sales" alone is just sales."""
    for place in result.places:
        name = plain_name(place.name)
        bare = re.sub(r"^(?:net|gross)\s+", "", name)
        twins = {plain_name(row) for row in place.rows} - {name}
        if name == f"net {bare}" and not _has("net", memo) and {bare, f"gross {bare}"} & twins:
            return Doubt("wrong_measure", 'the source says "net", the memo does not.')
        if name == bare and _has(f"net {re.escape(bare)}", memo) and f"net {bare}" in twins:
            return Doubt("wrong_measure", 'the memo says "net", the source does not.')
    return None


def plain_name(name: str) -> str:
    return " ".join(re.sub(r"\([^)]*\)|[^\w\s&-]", " ", name).lower().split())


def words_of(text: str) -> set[str]:
    """The words that carry meaning, with near-synonyms made equal."""
    found = set()
    for word in re.findall(r"[a-z][a-z&-]{2,}", text.lower()):
        single = word if word.endswith("ss") else word.removesuffix("s")
        names = [name for name, same in _SAME.items() if {word, single} & set(same.split())]
        if names:
            found |= set(names)
        elif word not in _COMMON and single not in _COMMON:
            found.add(single)
    return found


def is_named(name: str, text: str) -> bool:
    """Whether a text mentions a name, also as "European" for "Europe"."""
    said = words_of(text)
    return any(
        word in said or (len(word) > 4 and any(other.startswith(word[:5]) for other in said))
        for word in words_of(name)
    )


_POINTS_BACK = re.compile(
    r"\b(?:it|its|this|that|these|those|they|their|them"
    r"|the (?:total|amount|figure|balance|rest))\b",
    re.I,
)


def _sentence_before(number: MemoNumber) -> str:
    sentences = _sentences(number.lead)
    return sentences[-2] if len(sentences) > 1 else ""


def _said_names(number: MemoNumber, result: Result) -> set[str]:
    """The words the memo uses for what it measures.

    They may be in the sentence before: "Leases grew. Of these, 61% are due after 2012." That
    does not count if this sentence names a row of its own.
    """
    said = words_of(f"{number.sentence} {number.heading}")
    here = words_of(number.sentence)
    own = any(words_of(row) & here for place in result.places for row in place.rows)
    if _POINTS_BACK.search(number.sentence) or not own:
        said |= words_of(_sentence_before(number))
    return said


def _names(number: MemoNumber, result: Result) -> Doubt | None:
    said = _said_names(number, result)
    if not any(words_of(name) for name in _different_names(result.places)):
        return _table_names(said, result)
    if doubt := _sibling(number, result):
        return doubt
    names = [name for name in _different_names(result.places) if words_of(name)]
    margin = re.search(r"\bmargins?\b", number.sentence, re.I)
    for name in names:
        words = words_of(name)
        # "Total" and "Average" say too little to be a conflict. Any other name must fit.
        if words & said or (len(names) > 1 and margin and "revenue" in words):
            continue
        if len(names) > 1:
            return Doubt(
                "definition",
                f"the source has no figure for this; it is worked out from {_and(names)}.",
            )
        return Doubt("wrong_measure", f'the source calls this "{name}".')
    return None


def _sibling(number: MemoNumber, result: Result) -> Doubt | None:
    """The memo names "Truck leases" in full, the figure is from the row "Office leases"."""

    def stems(words: set[str]) -> set[str]:
        return {word[:5] for word in words}

    said = stems(words_of(f"{number.sentence} {number.heading}"))
    for place in result.places:
        own = stems(words_of(place.name))
        if own <= said:
            continue
        for row in place.rows:
            other = stems(words_of(row))
            if len(other) > 1 and other <= said and own & said and own & said <= other:
                return Doubt(
                    "wrong_measure", f'the memo names "{row}", the source figure is "{place.name}".'
                )
    return None


def _table_names(said: set[str], result: Result) -> Doubt | None:
    """For a row that is only called "Total": whether the table is about something else."""
    for place in result.places:
        own = words_of(f"{place.section} {place.title}") - {"usd", "dollar", "table"}
        if own and not (own | words_of(" ".join(place.rows))) & said:
            about = " ".join(f"{place.section} {place.title}".split())
            label = place.name or "a row without a name"
            return Doubt("wrong_measure", f'the source calls this "{label}", in "{about}".')
    return None


def _different_names(places: Sequence[Place]) -> list[str]:
    """Prose goes by its whole sentence: "to $431.0 million" does not say of what."""
    return list(dict.fromkeys(p.quote if p.prose else p.name or p.section for p in places))


def _and(names: Sequence[str]) -> str:
    return ", ".join(names[:-1]) + f" and {names[-1]}"
