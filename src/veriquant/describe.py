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
_MUST_BE_SAID = ("adjusted", "average", "organic", "pro forma")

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
_ELSEWHERE = re.compile(
    r"\b(?:from|compared|versus|vs|prior|previous|earlier|last|year-ago|against|than)\b", re.I
)


def doubt_about(number: MemoNumber, result: Result) -> Doubt | None:
    """The first plain sign that the memo describes something else, or None."""
    for check in (_periods, _lengths, _qualifiers, _names):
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


def _periods(number: MemoNumber, result: Result) -> Doubt | None:
    said = years_in(number.claim)
    if not said:
        if _ELSEWHERE.search(number.claim):
            return None  # "from $412.6 million": some earlier period, which the model must judge
        said = years_in(number.sentence) or years_in(number.heading)
    found = set()
    for place in result.places:
        found |= years_in(place.heading) or years_in(place.name) or years_in(place.quote)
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
        # "at an average price of $84.10" is how prices are given, not another measure.
        places = [p for p in result.places if p.unit.kind is not Kind.PER_SHARE]
        titles = " ".join(f"{_label(p)} {p.title if name == 'average' else ''}" for p in places)
        if _has(pattern, titles) and not _has(pattern, around):
            return Doubt("wrong_measure", f'the source says "{name}", the memo does not.')
    return None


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


def _names(number: MemoNumber, result: Result) -> Doubt | None:
    said = words_of(f"{number.sentence} {number.heading}")
    names = _different_names(result.places)
    if len(names) > 1:
        margin = re.search(r"\bmargins?\b", number.sentence, re.I)
        for name in names:
            words = words_of(name)
            if not words & said and not (margin and "revenue" in words):
                return Doubt(
                    "definition",
                    f"the source has no figure for this; it is worked out from {_and(names)}.",
                )
        return None
    if not words_of(names[0]) & said:
        name = names[0] or "nothing: its row has no name"
        return Doubt("wrong_measure", f'the source calls this "{name}".')
    return None


def _different_names(places: Sequence[Place]) -> list[str]:
    """Prose goes by its whole sentence: "to $431.0 million" does not say of what."""
    return list(dict.fromkeys(p.quote if p.prose else p.name or p.section for p in places))


def _and(names: Sequence[str]) -> str:
    return ", ".join(names[:-1]) + f" and {names[-1]}"
