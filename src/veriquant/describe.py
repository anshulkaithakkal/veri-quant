"""Doubts about whether the memo and the source describe the same thing.

A number can be in the source and still be wrong in the memo: the right digits under the wrong
name or period. The model judges that. These checks are a backstop for the plain cases,
and they can only take "proven" away, never give it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from veriquant.calculate import Result
from veriquant.columns import is_report, read_column, without_year_to_date
from veriquant.memo import MemoNumber
from veriquant.periods import when, without_base, years_back
from veriquant.source import Place, years_in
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
    "operating": r"operating|(?:provided by|used (?:in|by)|from) operations",
    "continuing": r"continuing",
    "recurring": r"(?:non-?)?recurring",
    "before tax": r"before (?:income )?tax(?:es)?|pre-?tax",
    "net of tax": r"net[- ]of[- ](?:income[- ])?tax(?:es)?|after[- ]tax",
}
# In the source's label, these matter even if the memo is silent about them. The others are often
# left out in good faith: "EPS" for "diluted EPS".
_MUST_BE_SAID = ("adjusted", "average", "organic", "pro forma", "gross", "before tax")
_YEAR_END = r"year-?end|period-?end|end of (?:the )?(?:year|period)|at (?:year|period) end|closing"
_TIMES = r"thereafter|later|beyond|after|before|within|less than|more than|due|current|prior"
_WHOLE = r"total|consolidated|company|group|all (?!other)[a-z]+s"

_SAME = {
    "revenue": "revenue sales turnover",
    "income": "income profit earnings loss margin eps",
    "cost": "cost expense spending spend",
    "staff": "staff employee headcount heads people workforce worker",
    "store": "store shop outlet",
    "dividend": "dividend payout",
    "tax": "tax taxes",
    "capex": "capex expenditure",
    "research": "research r&d",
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
    for check in (_growth, _periods, _lengths, _scope, _part, _names, _qualifiers):
        if doubt := check(number, result):
            return doubt
    return None


def _has(pattern: str, text: str) -> bool:
    return re.search(rf"(?<![\w-])(?:{pattern})(?![\w-])", text, re.I) is not None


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


_OPENING = re.compile(
    r"\s*(?:in|for|during|at|as of|by)\b[^,.;:]{0,40}?\b(?:19|20)\d\d\b", re.I
)  # "In 2024, revenue was $5 million and costs were $3 million"
_CONTRAST = re.compile(
    rf"{_ELSEWHERE.pattern}|\b(?:since|on the|behind|ahead of|up on|down on)\b", re.I
)


def plain_years(text: str) -> set[int]:
    """The years a text names, without limits and comparisons: "through 2044", "up from 2016"."""
    parts = re.split(r"[;:()\u2014]|,(?!\d)", _LIMIT.sub(" ", text))
    return set().union(*(years_in(part) for part in parts if not _CONTRAST.search(part)))


_YEAR_LIST = re.compile(
    r"\b(?:19|20)\d\d(?:,\s*(?:and\s+)?|\s+and\s+)(?:(?:19|20)\d\d(?:,?\s+and\s+|,\s*)?)+"
)


_ITS_YEAR = re.compile(
    r"\s*(?:in|for|during|at(?: the)? (?:end of|year-end)|at year-end)\s+(?:fiscal\s+)?"
    r"((?:19|20)\d\d)\b(?!\s*(?:to|and|-|\u2013|,\s*(?:19|20)\d\d))",
    re.I,
)


def _own_years(number: MemoNumber, direct: bool) -> set[int]:
    """The years that the words of this very figure name, or its table cell, or its heading."""
    if number.listed_year:
        return {number.listed_year}
    # "$388.4 million a year earlier", but not "up 10.6% from a year earlier".
    back = years_back(number.claim) if direct else None
    if back and not years_in(number.claim):
        base = plain_years(number.sentence[: number.sentence.find(number.text)])
        return {next(iter(base)) - back} if len(base) == 1 else set()
    if (listed := _YEAR_LIST.search(number.after)) and not years_in(number.after[: listed.start()]):
        return years_in(listed[0])  # "$5, $4 and $3 million in 2015, 2014 and 2013"
    before = number.claim[: max(0, number.claim.find(number.text))]
    if theirs := re.search(r"\b((?:19|20)\d\d)['\u2019]s\s+(?:[a-z]+\s+){0,2}$", before):
        return {int(theirs[1])}  # "against 2013's $3.6 billion"
    if (its := _ITS_YEAR.match(number.after)) and not number.formula:
        return {int(its[1])}  # "$4.3 billion in 2014, against $3.6 billion in 2013"
    if said := years_in(_LIMIT.sub(" ", number.claim)):
        # "In 2024, up from 2016, revenue was": the comparison does not count.
        return (plain_years(number.claim) or said) if len(said) > 1 else said
    if _ELSEWHERE.search(number.claim):
        return set()  # "from $412.6 million": some earlier period, which the model must judge
    end = _NEXT_PART.search(number.after)
    if said := years_in(_LIMIT.sub(" ", number.after[: end.start() if end else None])):
        return said
    if (opening := _OPENING.match(number.sentence)) and len(plain_years(number.sentence)) == 1:
        return years_in(opening[0])
    if years_in(_LIMIT.sub(" ", number.sentence)):
        return set()  # another clause has a year, which may or may not be meant
    return years_in(number.heading)


def _nearest_years(number: MemoNumber) -> set[int]:
    """The years of the nearest sentence before a figure that has any, or of its own."""
    for sentence in reversed(_sentences(number.lead)):
        if years := plain_years(sentence):
            return years
    return set()


def _source_years(said: set[int], result: Result) -> set[int]:
    found: set[int] = set()
    for place in result.places:
        if place.prose and years_back(place.name) and (at := when(place)):
            found.add(at[0])  # "compared with $412.6 million the year before"
            continue
        texts = (place.heading, place.name, place.quote)
        if place.prose:
            texts = tuple(map(without_base, texts))
        found |= next(
            (years for text in texts if (years := years_in(_LIMIT.sub(" ", text)))), set()
        )
        columns = set().union(*(years_in(heading) for heading in place.headings))
        # Payments due in 2008 to 2012, in a table as of 2007, belong to 2007 as well.
        if not said & columns:
            if _AS_OF.search(place.title):
                found |= years_in(place.title)
            if columns and said and min(columns) > max(said) and _AS_OF.search(place.title):
                found |= said
    return found


def _allowed_years(number: MemoNumber, said: set[int], result: Result) -> set[int]:
    """The start of 2011 is the end of 2010, and a year that ends in January 2008 is 2007's."""
    allowed = set(said)
    if re.search(r"\b(?:start|beginning) of\b", number.claim, re.I):
        allowed |= {year - 1 for year in said}
    labels = " ".join(f"{_label(place)} {place.title} {place.quote}" for place in result.places)
    allowed |= {
        year + 1
        for year in said
        if re.search(rf"\b(?:january|february)\b[\s\d,]*\b{year + 1}\b", labels, re.I)
    }
    return allowed


def _periods(number: MemoNumber, result: Result) -> Doubt | None:
    if number.formula and not years_in(number.formula):
        return None  # "(5,692 - 5,120) / 5,120" uses last year's figure on purpose
    said = _own_years(number, result.is_direct)
    # "At the end of 2007, payments due in 2009": the table has a column for one of them.
    columns = {year for p in result.places for name in p.headings for year in years_in(name)}
    said = said & columns or said
    found = _source_years(said, result)
    after = _AFTER_YEAR.search(number.claim)
    if after and found and result.is_direct and max(found) <= int(after[1]):
        return Doubt(
            "wrong_period", f"the memo is about after {after[1]}, the source figure is not."
        )
    if len(said) != 1 or not found or _allowed_years(number, said, result) & found:
        return None
    return Doubt(
        "wrong_period",
        f"the memo is about {_list(said)}, the source figure is for {_list(found)}.",
    )


def period_note(number: MemoNumber, result: Result) -> str:
    """What to tell the reader if the memo's years do not fit, but none is clearly the figure's."""
    if number.formula or _ELSEWHERE.search(number.claim):
        return ""
    own = _own_years(number, result.is_direct)
    near = own or _nearest_years(number)
    found = _source_years(near, result)
    if not near or not found or _allowed_years(number, near, result) & found:
        return ""
    return (
        f"the nearest year in the memo is {_list(near)}, the source figure is for {_list(found)}."
    )


def _list(years: set[int]) -> str:
    return " and ".join(str(year) for year in sorted(years))


def _lengths(number: MemoNumber, result: Result) -> Doubt | None:
    def lengths(text: str) -> set[str]:
        text = without_year_to_date(_FRACTION.sub(" ", text))
        return {name for name, pattern in _LENGTHS.items() if _has(pattern, text)}

    said = lengths(number.claim) or lengths(number.sentence)
    found = set()
    for place in result.places:
        if not place.prose and read_column(place.heading).year_to_date:
            continue  # `match` compares these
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
    "only": r"only (?:the|for|those|in|at|one)|^\\W*only|solely",
}
_MEMO_ONLY = r"(?<!interest[- ])(?<!principal[- ])only"
_WHOLE_OR_SINGLE = re.compile(
    r"\b(?:single|one(?!\s+(?:years?|quarters?|months?|weeks?|percent|time)\b)|"
    rf"{_MEMO_ONLY}|sole(?:ly)?|alone"
    r"|largest|biggest|smallest|all|entire(?:ly)?|each|every|whole|individual)\b",
    re.I,
)


_LONG = 300  # a "sentence" beyond this is a list or a table that lost its line breaks


def _own_words(place: Place) -> tuple[str, str]:
    """The label of a figure, or the sentence it stands in, and the footnote its label points to."""
    sentence = place.quote if len(place.quote) <= _LONG else place.name
    return (sentence if place.prose else _label(place), place.note)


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


_PER_YEAR = r"cagr|compound(?:ed)?|annuali[sz]ed"
_YEARS_LONG = re.compile(
    r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)[- ]years?\b", re.I
)
_WORDS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def _growth(number: MemoNumber, result: Result) -> Doubt | None:
    """A growth rate per year is not the growth over all of the years."""
    said = f"{number.claim} {number.heading}"
    per_year = _has(_PER_YEAR, said)
    years = result.term.years
    if years is None:
        dates = [years_in(place.heading) or years_in(place.name) for place in result.places]
        apart = {year for each in dates for year in each}
        if per_year and result.term.relative and apart and max(apart) - min(apart) > 1:
            return Doubt(
                "definition", "the memo gives growth per year, the calculation gives all of it."
            )
        return None
    if not per_year and not _has(
        r"annual(?:ly)?|(?:per|a|each) year(?! (?:earlier|ago|before))", said
    ):
        return Doubt(
            "definition", "the calculation gives growth per year, the memo does not say so."
        )
    if length := _YEARS_LONG.search(number.claim):
        word = length[1].lower()
        stated = _WORDS.index(word) + 2 if word in _WORDS else int(word)
        if stated != years:
            return Doubt(
                "wrong_period_length", f"the memo says {stated} years, the source covers {years}."
            )
    return None


_COLUMN_KINDS = frozenset(
    {
        "three",
        "six",
        "nine",
        "twelve",
        "restated",
        "audited",
        "unaudited",
        "reported",
        "actual",
        "fiscal",
        "note",
        "fair",
        "carrying",
    }
    | {"jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}
    | {"cost", "budget", "plan", "high", "book", "notional", "gross", "adjustment", "share"}
)


# Headings made of these words only say what is measured: "Interest rate", "Asset fair value".
_MEASURES = frozenset(
    {"rate", "price", "interest", "asset", "liability", "income", "cost", "revenue", "yield"}
    | {
        "fair",
        "carrying",
        "book",
        "notional",
        "principal",
        "share",
        "security",
        "number",
        "maturity",
    }
    | {"unit", "effective", "weighted-average", "outstanding", "gain", "loss", "exercise", "market"}
    | {
        "approximate",
        "paid",
        "purchased",
        "term",
        "life",
        "cash",
        "equity",
        "debt",
        "tax",
        "dollar",
    }
)
_BENCHMARK = re.compile(
    r"\b(?:index|peers?|s&p|composite|russell|nasdaq|dow jones|industry)\b", re.I
)


def _is_no_part(place: Place, others: Sequence[str]) -> bool:
    """Whether a column is a measure or the company itself, and not one part of the business."""
    if words_of(place.heading) <= _MEASURES:
        return True
    # A table of stock returns has a column for the company next to those for an index.
    return any(map(_BENCHMARK.search, others)) and not _BENCHMARK.search(place.heading)


_INVESTED = re.compile(r"\b(?:returns?|returned|worth|invest\w*)\b", re.I)


def _is_own_return(number: MemoNumber, result: Result) -> bool:
    """Whether the memo gives the company's return, from its row or column among indexes."""
    return _INVESTED.search(number.sentence) is not None and all(
        not _BENCHMARK.search(f"{place.name} {place.heading} {number.claim}")
        and any(map(_BENCHMARK.search, (*place.headings, *place.rows)))
        for place in result.places
    )


def _part(number: MemoNumber, result: Result) -> Doubt | None:
    """A column for one part, next to a column for the whole, that the memo does not name."""
    memo = f"{number.sentence} {number.heading} {_sentence_before(number)}"
    for place in result.places:
        if is_report(place):
            # "Nov-26 Actual" is a version of the whole, "Europe Actual" is a part.
            parts = {read_column(heading).part for heading in place.headings}
            part = read_column(place.heading).part
            if words_of(part) and len(parts) > 1 and not is_named(part, memo):
                return Doubt("wrong_scope", f'the source gives it only for "{place.heading}".')
            continue
        if not place.prose and place.heading and not read_column(place.heading).part:
            continue  # "YTD" next to "Jan" and "Feb"
        others = [heading for heading in place.headings if heading != place.heading]
        named = words_of(place.heading) - _COLUMN_KINDS
        # Columns for Europe and Asia, and a memo that names neither.
        parts = [words for heading in others if (words := words_of(heading) - _COLUMN_KINDS)]
        whole = re.search(rf"\b(?:{_WHOLE}|{_TIMES})\b", place.heading, re.I)
        divided = named and any(part != named for part in parts) and not whole
        if divided and _is_no_part(place, others):
            divided = False
        if divided and not is_named(place.heading, memo):
            return Doubt("wrong_scope", f'the source gives it only for "{place.heading}".')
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
        in_source = rf"(?:weighted[- ])?(?:{pattern})" if name == "average" else pattern
        if _has(pattern, number.claim) and not _has(in_source, everything):
            rows = {row for place in result.places for row in place.rows}
            if name == "net of tax" and not any(_has(pattern, row) for row in rows):
                continue  # "after-tax profit" for a row called "Net income"
            if name == "average" and re.search(r" [+/] ", result.term.text):
                continue  # an average the calculation makes
            if number.formula or _is_about_another_row(pattern, number, result):
                continue
            return Doubt("wrong_measure", f'the memo says "{name}", the source does not.')
    around = f"{number.sentence} {number.heading}"
    for name in _MUST_BE_SAID:
        pattern = _QUALIFIERS[name]
        places = [place for place in result.places if name != "average" or _level(place)]
        if " / " in result.term.text and name == "average":
            # Earnings per share always go by the average number of shares.
            places = [place for place in places if not place.counts_shares]
        # A title can speak of gross amounts and still have a row for what the memo names.
        titles = " ".join(map(_label, places))
        if name == "average":
            titles += " average" * any(_title_averages(place, around) for place in places)
        said = "average|averaged?|avg|mean|typical(?:ly)?" if name == "average" else pattern
        spelled = any(says_initials(place.name, around) for place in places)
        if _has(pattern, titles) and not _has(said, around) and not spelled:
            return Doubt("wrong_measure", f'the source says "{name}", the memo does not.')
    return _net(around, result)


_BALANCES = re.compile(
    r"\b(?:balances?|assets|loans|deposits|equity|liabilities|capital|debt|borrowings)\b", re.I
)


def _title_averages(place: Place, memo: str) -> bool:
    """Whether "average" in a table's title is about this figure.

    "Average balances" covers every row. "Revenue and average headcount" does not cover revenue.
    """
    if any(_has(_QUALIFIERS["average"], name) for name in (*place.rows, *place.headings)):
        return False  # the rows that are averages say so
    phrases = re.findall(
        rf"\b(?:{_QUALIFIERS['average']}|averages)(?!\w)([^,;.(|\n]*)", place.title, re.I
    )
    for phrase in phrases:
        first = re.split(r"\band\b|&", phrase)[0]
        if not words_of(first) or _BALANCES.search(phrase):
            return True
        if is_named(first, f"{memo} {_label(place)}"):
            return True
    return False


def average_note(number: MemoNumber, result: Result) -> str:
    """What to tell the reader if only the title of the table speaks of averages."""
    memo = f"{number.sentence} {number.heading}"
    average = _QUALIFIERS["average"]
    in_title = any(_has(average, p.title) and _level(p) for p in result.places)
    if not in_title or _has(average, memo) or any(_has(average, _label(p)) for p in result.places):
        return ""
    if any(_title_averages(place, memo) for place in result.places):
        return ""
    return 'the title of the table says "average", the memo does not.'


def _is_about_another_row(pattern: str, number: MemoNumber, result: Result) -> bool:
    """Whether "adjusted" in the memo belongs to another row that the memo names as well.

    "Net income was half of adjusted EBITDA." But "adjusted net income" is not "Net income".
    """
    said = words_of(number.sentence)
    used = set().union(*(words_of(place.name) for place in result.places))
    rows = {row for place in result.places for row in place.rows if _has(pattern, row)}
    others = [words_of(row) for row in rows]
    return bool(used) and used <= said and any(row <= said and row - used for row in others)


_WEIGHTED = re.compile(
    r"\bweighted[- ]average\b.*\b(?:rates?|coupons?|yields?|prices?|lif\w+|terms?|maturit\w+"
    r"|discounts?|fair values?|shares)\b",
    re.I,
)


def _level(place: Place) -> bool:
    """Whether an average of this figure is something else than the figure.

    An average balance is not the balance at the end of the year. Prices and rates over a period
    are averages by nature, unless the table also has the one at the end.
    """
    if place.unit.kind in (Kind.PER_SHARE, Kind.PERCENT, Kind.PERCENT_UNSTATED, Kind.RATIO):
        return any(_has(_YEAR_END, name) for name in (*place.rows, *place.headings))
    return not _WEIGHTED.search(_label(place))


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


# "Liability at December 31, 2006" says when, the title of its table says of what.
_BALANCE_AT = re.compile(r"\s*(?:liability|balance|reserve|amount)s?,?\s+(?:at|as of|on)\b", re.I)


def _name_words(name: str) -> set[str]:
    return set() if _BALANCE_AT.match(name) else words_of(name)


def says_initials(name: str, text: str) -> bool:
    """Whether a text says "GOP" or "F&B" for "Gross operating profit" or "Food and beverage"."""
    words = re.findall(r"[A-Za-z]+", re.sub(r"\([^)]*\)", " ", name))
    short = "".join("&" if word.lower() == "and" else word[0].upper() for word in words)
    return len(short) > 2 and re.search(rf"(?<![\w&]){re.escape(short)}(?![\w&])", text) is not None


def _said_names(number: MemoNumber, result: Result) -> set[str]:
    """The words the memo uses for what it measures.

    They may be in the sentence before: "Leases grew. Of these, 61% are due after 2012." That
    does not count if this sentence names a row of its own.
    """
    said = words_of(f"{number.sentence} {number.heading}")
    here = words_of(number.sentence)
    own = any(words_of(row) & here for place in result.places for row in place.rows)
    before = words_of(_sentence_before(number))
    # Or if the sentence before names the source's row in full, with more than one word.
    names = [words_of(place.name) for place in result.places]
    named = any(len(name) > 1 and name <= before for name in names)
    if _POINTS_BACK.search(number.sentence) or not own or named:
        said |= before
    return said


def _names(number: MemoNumber, result: Result) -> Doubt | None:
    if number.formula and not words_of(number.formula):
        return None  # a formula of bare numbers names nothing, so nothing can conflict
    if number.in_working:
        said = words_of(f"{number.formula} {number.sentence}")
    else:
        said = _said_names(number, result)
    names = [name for name in _different_names(result.places) if _name_words(name)]
    if _is_own_return(number, result):
        return None
    if (free_cash := _is_free_cash_flow(number, result)) is not None and len(names) > 1:
        reason = f"it is unclear whether {_and(names)} give free cash flow for that year."
        return None if free_cash else Doubt("definition", reason)
    if not names:
        return _table_names(number, said, result)
    if doubt := _sibling(number, result):
        return doubt
    if _whole_column(result):
        return None
    margin = re.search(r"\bmargins?\b", number.sentence, re.I)
    strange = [
        name
        for name in names
        if not words_of(name) & said and not says_initials(name, number.sentence)
    ]
    if margin and len(names) > 1:
        strange = [name for name in strange if "revenue" not in words_of(name)]
    if not strange:
        return None
    if len(names) == 1:
        return Doubt("wrong_measure", f'the source calls this "{names[0]}".')
    # For a share or a sum, the memo may name only a part or only the whole: "61% due after 2012".
    # Not if it names a row in full that the calculation leaves out.
    one_table = len({place.source for place in result.places}) == 1
    difference = result.term.is_change and not result.is_movement and one_table
    if len(strange) < len(names) and not difference and not _unused_row(number, result):
        return None
    return Doubt(
        "definition", f"the source has no figure for this; it is worked out from {_and(names)}."
    )


_OPERATING_CASH = re.compile(r"\bcash\b.*\boperat\w+|\boperating cash\b", re.I)
_CAPITAL_SPENDING = re.compile(
    r"\b(?:capex|capital (?:expenditures?|spending|investments?))\b"
    r"|\b(?:purchases?|additions?|payments?)\b.*\b(?:property|equipment|fixed assets)\b",
    re.I,
)


def _is_free_cash_flow(number: MemoNumber, result: Result) -> bool | None:
    """Cash from operations less capital spending in the same year: the usual meaning of the name.

    False if the calculation takes something else for it. None if this is not about it.
    """
    if not re.search(r"\bfree cash flow\b|\bFCF\b", number.sentence, re.I):
        return None
    if len(result.places) != 2 or not re.search(r" [-+] ", result.term.text):
        return None
    cash, spent = result.places
    if not _OPERATING_CASH.search(cash.name):
        return None
    years = years_in(cash.heading), years_in(spent.heading)
    assert cash.cell.value is not None
    less = result.term.value < cash.cell.value * (cash.unit.scale or 1)
    return bool(_CAPITAL_SPENDING.search(spent.name)) and years[0] == years[1] and less


def _whole_column(result: Result) -> bool:
    """Whether the calculation adds up every row of a table: "all seven sites cover 3.2 acres"."""
    first = result.places[0]
    named = [row for row in first.rows if not re.match(rf"\s*(?:{_WHOLE})\b", row, re.I)]
    one_column = len({(place.source, place.column) for place in result.places}) == 1
    added = result.term.addends == len(result.places) > 1
    return one_column and added and len(result.places) == len(named)


def _unused_row(number: MemoNumber, result: Result) -> bool:
    said = words_of(number.claim)
    used = {place.name for place in result.places}
    known = set().union(*(words_of(name) for name in used))
    rows = {row for place in result.places for row in place.rows} - used
    return any(words_of(row) and words_of(row) <= said and words_of(row) - known for row in rows)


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


def _table_names(number: MemoNumber, said: set[str], result: Result) -> Doubt | None:
    """For a row that is only called "Total": whether the table is about something else."""
    for place in result.places:
        own = words_of(f"{place.section} {place.title}") - {"usd", "dollar", "table"}
        if not place.name.strip() or years_in(place.name):
            own |= words_of(place.heading)  # "October 2013" says when, the column says what
        if own & said:
            continue
        dollars = number.unit.scale in (None, 1) and _has("per share|eps", number.sentence)
        per_share = number.unit.kind is Kind.PER_SHARE or dollars
        if per_share and re.match(r"(?:basic|diluted)\b", place.name, re.I):
            continue
        # Next to "Equity" and "Debt", "Total" is not what the memo calls equity.
        here = words_of(number.sentence)
        named = [
            row for row in dict.fromkeys(place.rows) if words_of(row) and words_of(row) <= here
        ]
        if len(named) == 1 and result.is_direct:
            return Doubt(
                "wrong_measure",
                f'the memo names "{named[0]}", the source figure is "{place.name or "unnamed"}".',
            )
        if own and not words_of(" ".join(place.rows)) & said:
            about = " ".join(f"{place.section} {place.title}".split())
            label = place.name or "a row without a name"
            return Doubt("wrong_measure", f'the source calls this "{label}", in "{about}".')
    return None


def _different_names(places: Sequence[Place]) -> list[str]:
    """Prose goes by its whole sentence: "to $431.0 million" does not say of what."""
    return list(dict.fromkeys(p.quote if p.prose else p.name or p.section for p in places))


def _and(names: Sequence[str]) -> str:
    return ", ".join(names[:-1]) + f" and {names[-1]}"
