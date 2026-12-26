"""Find every number in a memo, and say what it is.

Code does this, not the model, so that no number can be skipped without a trace: every
digit in the memo belongs to exactly one `MemoNumber`. A number is either checked or has
a `NotChecked` reason. When the text is unclear, the number is checked, and `problem`
says why it cannot be read.
"""

import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum

from veriquant.source import NUMBER
from veriquant.units import (
    CURRENCY,
    PERCENT_KINDS,
    TIME_KINDS,
    TIME_WORD,
    Kind,
    Unit,
    currency_code,
    currency_in,
    is_rate,
    kind_in,
    scale_in,
    time_kind,
    unit_of_line,
)


class NotChecked(StrEnum):
    FORECAST = "forecast"  # only the model can say this, see `may_be_forecast`
    IN_WORDS = "in_words"
    DATE = "date"
    NUMBERING = "numbering"
    REFERENCE = "reference"
    LINK = "link"
    PERIOD = "period"  # "the 12 months ended", "10-year notes"
    RANK = "rank"  # "the 3rd largest"
    CONSTANT = "constant"  # the 1 and the 3 in "divided by 3, minus 1"
    UNIT = "unit"  # the 000 in "\u00a3'000"


class Hedge(StrEnum):
    ABOUT = "about"
    NEARLY = "nearly"  # and just under
    OVER = "over"
    AT_LEAST = "at least"
    UNDER = "under"
    AT_MOST = "up to"
    UNCLEAR = "unclear"  # "not more than", said some other way


class Direction(StrEnum):
    UP = "up"
    DOWN = "down"
    BETTER = "better"  # up or down depends on what is measured
    WORSE = "worse"
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class MemoNumber:
    id: int  # its place in the memo, from 1
    line: int
    text: str  # as written: "$47.4 million"
    claim: str  # the words around it, for the report
    sentence: str
    skip: NotChecked | None = None
    value: Decimal | None = None  # in `unit`, with the sign as written
    decimals: int = 0
    unit: Unit = field(default_factory=Unit)
    problem: str = ""  # why a checked number has no value
    sign_unclear: bool = False  # "(94)" in a sentence: a negative, or an aside?
    hedge: Hedge | None = None
    direction: Direction | None = None
    heading: str = ""  # the heading above it
    labels: tuple[str, ...] = ()  # in a table: row name, column heading, top-left cell
    may_be_forecast: bool = False
    start: int = 0
    end: int = 0
    lead: str = ""  # the memo just before it: the nearest year, and what "it" refers to
    after: str = ""  # the rest of its sentence
    formula: str = ""  # for a figure inside a written calculation: the words next to it
    in_working: bool = False  # it is in a table column that says how a figure was worked out
    is_level: bool = False  # "rose to $5 million" gives where it ended, not by how much it rose
    is_paired: bool = False  # "from $4 million to $5 million": the memo gives both ends
    moved_from: int | None = None  # where in the memo the other end stands
    clash: str = ""  # the memo contradicts itself: "rose from $5 million to $4 million"
    row: str = ""  # in a table: the row's other cells that give no amount, such as its period
    listed_year: int | None = None  # 2023 for the $4 in "$5 and $4 million in 2024 and 2023"

    @property
    def only_size(self) -> bool:
        """ "Changed by $5 million" says how much, and not which way."""
        moved = re.search(r"\b(?:chang(?:e|es|ed)|moved|swung|swing)\b", self.claim, re.I)
        denied = re.search(r"\b(?:not|never|no|without)\b|n't", self.claim, re.I)
        positive = self.value is not None and self.value >= 0 and not self.sign_unclear
        return bool(self.direction is Direction.UNCLEAR and moved and positive and not denied)


@dataclass(frozen=True)
class Memo:
    text: str  # cleaned of Markdown marks, with every position unchanged
    numbers: tuple[MemoNumber, ...]
    hidden: tuple[str, ...] = ()  # comments and tags with digits, which a reader does not see

    @property
    def checked(self) -> tuple[MemoNumber, ...]:
        return tuple(number for number in self.numbers if number.skip is None)


# --- cleaning -----------------------------------------------------------------

_MARKS = str.maketrans(
    {"*": " ", "`": " ", "\\": " ", "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2212": "-"}
)


def _blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match[0])


_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
# Only what has the form of a tag. "<budget of $240.0 million" is text that a reader sees.
_TAG = re.compile(
    r"</?(?:a|abbr|b|big|blockquote|br|center|cite|code|dd|del|details|div|dl|dt|em|figcaption"
    r"|figure|font|h[1-6]|hr|i|img|ins|kbd|li|mark|ol|p|pre|s|section|small|span|strike|strong|sub"
    r"|summary|sup|table|tbody|td|tfoot|th|thead|tr|tt|u|ul)"
    r"(?:\s+[A-Za-z][\w:-]*\s*=\s*(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"'<>]+)|\s+hidden|\s+open)*\s*/?>",
    re.I,
)


def without_comments(text: str) -> str:
    """The memo as a reader sees it: a comment could give the model instructions."""
    return _COMMENT.sub(_blank, text)


def _hidden(text: str) -> tuple[str, ...]:
    """Comments and tags that hold digits. They are not checked, so the user must hear of them."""
    found = [*_COMMENT.finditer(text), *_TAG.finditer(without_comments(text))]
    # The size of a picture or a table is not a figure.
    layout = r"\b(?:width|height|size|colspan|rowspan|style|class|id|border|href|src|h[1-6])\b"
    return tuple(
        " ".join(match[0].split())
        for match in found
        if re.search(r"\d", match[0]) and not (match[0][1] != "!" and re.search(layout, match[0]))
    )


def _clean(text: str) -> str:
    """Blank out what a reader does not see, keeping every other character in place."""
    text = text.replace("\r\n", " \n").replace("\r", "\n").replace("\\|", "  ")
    text = _TAG.sub(_blank, without_comments(text))
    text = re.sub(r"&(?:#\w+|\w+);|~~", _blank, text)
    text = re.sub(r"(?<!\w)_+|_+(?!\w)", _blank, text)
    return text.translate(_MARKS)


# --- what is not an amount ----------------------------------------------------

_SCALE = r"(?:thousand|million|billion|trillion|mln|bln)\b"
_NOT_A_UNIT = rf"(?![\w%]|[.,]\d|\s*(?:%|per\s?cent|{_SCALE}|bps|pp\b|basis|percentage))"

_LINK = re.compile(
    r"https?://[^\s)>\]]+|www\.[^\s)>\]]+|(?<=\]\()[^)\s]+|[\w.+-]+@[\w-]+\.[\w.]+"
    r"|[\w./-]*\w\.(?:csv|xlsx?|pdf|docx?|pptx?|md|txt|html?)\b"
)
_HEADING_NUMBER = re.compile(r"\s{0,3}#{1,6}\s+(\d{1,3}(?:\.\d{1,3})*[.):]?)(?=\s+[A-Z(])")
_LIST_NUMBER = re.compile(r"\s*(?:[-+\u2022]\s+)?(\(?\d{1,3}(?:\.\d{1,3})*[.)])(?=\s)")
_ORDINAL = re.compile(r"(?<![\w.,])\d+(?:st|nd|rd|th)\b", re.I)

_REFERENCES = [
    re.compile(
        r"\[\^?\d+\]|[\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+|(?<=[A-Za-z])\((?:[1-9]|1\d)\)"
    ),
    re.compile(rf"\bItems?\s+\d{{1,2}}[A-C]?\b{_NOT_A_UNIT}"),
    re.compile(rf"#\d+{_NOT_A_UNIT}"),
    re.compile(
        r"\b(?:pages?|pp?\.|notes?|footnotes?|tables?|figures?|fig\.|charts?|exhibits?|appendix"
        r"|sections?|slides?|chapters?|paragraphs?|steps?|schedules?|lines?|no\.|part)"
        rf"\s+\d{{1,4}}(?:\.\d+)*[A-Za-z]?\b(?:\s*(?:-|\u2013|and|to|&)\s*\d{{1,4}}\b{_NOT_A_UNIT})?"
        rf"{_NOT_A_UNIT}",
        re.I,
    ),
    # Names that contain a number.
    re.compile(
        r"\b(?:S&P|Russell|Fortune|FTSE|Nasdaq|Nikkei|Stoxx|CAC|DAX|ASX|ASC|IFRS|IAS|ASU|SAB|SFAS"
        r"|FAS|ISO|Topic|Rule|Regulation|Form|Level|Tier|Phase|Basel|Scope|Article|Stage|Series"
        rf"|Type|Version)\s+\d[\d-]*[A-Za-z]?\b{_NOT_A_UNIT}"
    ),
    re.compile(r"(?<![\w$\u20ac\u00a3\u00a5.,])3M\b(?!\s+(?:shares|units|people|customers))"),
    re.compile(r"\b(?:10-?[KQ]|8-K|20-F|6-K|S-[1-4]|401\(k\)|401k|G7|G20|24/7|[45]G|[23]D)(?!\w)"),
    re.compile(
        rf"\b(?!(?:{CURRENCY}|Rs|INR|US|Fr|kr)\d)(?:[A-Z]{{2,}}-\d+|[A-Za-z]+\d+[A-Za-z]?)(?:-\d+)?\b{_NOT_A_UNIT}"
    ),
]

_MONTH = (
    r"(?:(?i:jan(?:uary)?|feb(?:ruary)?|apr(?:il)?|june?|july?|aug(?:ust)?|sept?(?:ember)?"
    r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)|Mar(?:ch)?|MARCH|May|MAY)\b\.?"
)
_YEAR = r"(?:19|20)\d\d"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_FRESH = r"(?<![\w.,])"  # \b would find "5 December" in "4.5 December" and "200" in "1,200"
_THINGS = (
    r"(?:employees|staff|people|persons|stores|shops|sites|locations|customers|subscribers|members"
    r"|users|clients|units|shares|orders|contracts|jobs|tons|tonnes|vehicles|homes|beds|seats|new"
    r"|full-?time|active)\b"
)
_DATES = [
    re.compile(rf"\b{_MONTH}\s+{_DAY},?\s+{_YEAR}\b"),
    re.compile(rf"{_FRESH}{_DAY}\s+(?:of\s+)?{_MONTH}(?:,?\s+{_YEAR}\b)?"),
    re.compile(rf"\b{_MONTH},?\s*[-\s]\s*(?:{_YEAR}|'\d\d)\b"),
    re.compile(rf"\b{_MONTH}-\d\d\b"),
    re.compile(rf"\b{_MONTH}\s+{_DAY}\b(?!\s+{_THINGS}){_NOT_A_UNIT}"),
    re.compile(
        rf"{_FRESH}{_YEAR}-\d\d-\d\d\b|{_FRESH}\d{{1,2}}([/.-])\d{{1,2}}\1(?:{_YEAR}|\d\d)\b"
    ),
    re.compile(
        rf"\b(?:Q[1-4](?:\s*[-\u2013/]\s*Q?[1-4])?|H[12]|[1-4]Q|[12]H)"
        rf"(?:\s*(?:of\s+)?(?:(?:FY|CY)\s*)?{_YEAR}|\s*(?:FY|CY|')\s*\d\d|(?<=[QH])\d\d)?\b(?!%)"
    ),
    re.compile(
        rf"\b(?:FY|CY)\s*'?(?:{_YEAR}|\d\d)(?:\s*[/\u2013-]\s*(?:{_YEAR}|\d\d))?[AEF]?\b(?!%)"
    ),
    re.compile(rf"{_FRESH}{_YEAR}\s*[-\u2013/]\s*(?:{_YEAR}|\d\d)\b{_NOT_A_UNIT}"),
    re.compile(r"(?<![\w'])'\d\d\b(?!%)"),
    re.compile(rf"{_FRESH}\d{{1,2}}:\d\d(?:\s?[ap]\.?m)?\b|{_FRESH}\d{{1,2}}\s?[ap]m\b", re.I),
    re.compile(r"\b(?:1st|2nd|3rd|4th)\s+(?:quarter|half)\b", re.I),
]
# --- lengths of time ----------------------------------------------------------

# "Debt matures in 10.8 years on average" is a claim. "The 12 months ended" and "over 5 years"
# only say what period something else covers. If unsure, it is a claim.
_DURATION = re.compile(
    rf"{_FRESH}\d[\d,]*(?P<part>\.\d+)?(?:\s*(?:-|\u2013|to|or)\s*\d+(?:\.\d+)?)?(?P<gap>[\s-]+)"
    rf"(?:(?:business|trading|calendar|consecutive|straight)\s)?{TIME_WORD}\b",
    re.I,
)
# What is measured in time. Not "long-term debt" or "in terms of".
_MEASURE = (
    r"(?:maturit(?:y|ies)|matur(?:es?|ed|ing)|li(?:fe|ves)|tenors?|durations?|runway|payback"
    r"|(?<!long-)(?<!short-)(?<!near-)(?<!long )(?<!short )(?<!in )terms?"
    r"(?!\s+(?:of\s+(?!the\b)|loans?|notes?|debt|facilit|deposits?)))"
)
_MEASURED = re.compile(
    rf"\b(?:{_MEASURE}|d[sip]o|lengthen\w*|shorten\w*|vest(?:s|ed|ing)?)\b"
    r"|\bdays\b.*\b(?:outstanding|sales|payables?|inventory|receivables?)\b|\bmonths of cash\b",
    re.I,
)
_ITS_MEASURE = re.compile(rf"[\s-]+(?:[\w-]+\s+){{0,2}}{_MEASURE}\b", re.I)
_PAST_OR_NEXT = re.compile(
    r"\b(?:last|past|next|previous|prior|preceding|following|trailing|latest|first|final)\s+$", re.I
)
_LABEL_BEFORE = re.compile(r"\b(?:over|in|within|for|during|after|every|each)\s+(?:the\s+)?$", re.I)
_LABEL_AFTER = re.compile(
    r"\s+(?:ended|ending|ago|earlier|later|before|prior|through|periods?|to\s+(?-i:[A-Z]))", re.I
)


def _is_label(match: re.Match[str], words: str) -> bool:
    """Whether a length of time only names a period, so that there is nothing to check."""
    before = _before(words, match.start())
    after = words[match.end() : match.end() + _NEAR]
    if match["part"]:
        return False
    if _LABEL_AFTER.match(after) or _PAST_OR_NEXT.search(before):
        return True
    if "-" in match["gap"]:  # "10-year notes" are a name, a "5-year term" is a claim
        return _ITS_MEASURE.match(after) is None
    end = _CLAUSE_END.search(after)
    clause = f"{_clause_before(before)}{match[0]}{after[: end.start() if end else None]}"
    return _LABEL_BEFORE.search(before) is not None and _MEASURED.search(clause) is None


_BARE_YEAR = re.compile(
    rf"(?<![\d$\u20ac\u00a3\u00a5.,]){_YEAR}[AEF]?{_NOT_A_UNIT}(?!\s+{_THINGS})"
)

_NUMBER_WORD = (
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
    r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
    r"|hundred|thousand)"
)
_IN_WORDS = [
    re.compile(
        r"\b(?:(?:doubl|tripl|quadrupl|halv)(?:e[ds]?|ing)|(?:single|double|triple)-digit"
        r"|(?:two|three|four|five|six|seven|eight|nine|ten|(?<![\d.,])\d+(?:\.\d+)?)-?\s?fold"
        r"|(?:a|one|two)[- ]thirds?|(?:one|three)[- ]quarters?(?=\s+of\b)|dozens?)\b",
        re.I,
    ),
    # Not "first half", "half-year" or "in a quarter", which are periods.
    re.compile(
        r"(?<!first[ -])(?<!second[ -])(?<!last )(?<!latter )(?<!this )(?<!each )\bhalf\b"
        r"(?![- ]?year)|(?<!\bin )(?<!\bfor )(?<!during )(?<!within )(?<!once )\ba quarter\b",
        re.I,
    ),
    re.compile(
        rf"\b{_NUMBER_WORD}(?:[- ](?:and )?{_NUMBER_WORD})*[- ]"
        r"(?:(?:million|billion|trillion|percent|per cent|percentage points?|points?"
        r"|basis points?|times|cents|dollars|euros)\b|%)",
        re.I,
    ),
    re.compile(rf"\b{_NUMBER_WORD}[- ](?:hundred|thousand)\b", re.I),
]

# --- amounts ------------------------------------------------------------------

_FRACTIONS = "\u00bc\u00bd\u00be\u2150-\u215e"
_DIGITS = rf"(?:[\d{_FRACTIONS}](?:[\d.,'\u2019{_FRACTIONS}]*[\d{_FRACTIONS}])?|(?<![\w.])\.\d+)"
_UNIT = (
    r"(?P<scale>(?:\s{0,4}|-)(?:thousand|million|billion|trillion|mln|bln)\b"
    r"|(?:[kK]|[mM][nN]|MM|mm|[mM]|[bB][nN]|[bB]|tn|TN)(?![\w'])"
    r"|(?<=\d)\s(?:[mM][nN]|MM|mm|[mM]|[bB][nN])(?![\w']))?"
    r"(?P<measure>\s?%[\s-]?(?:points?|pts?)\b|[\s-]?percentage[\s-]points?\b|\s{0,4}%"
    r"|[\s-]?per\s?cent\b|[\s-]?pct\b|\s?ppts?\b|\s?pp\b|\s?pts?\b|[\s-]basis[\s-]points?\b"
    r"|\s?bps?\b|\spoints?\b|x\b|\s?times\b|\scents?\b|\s?\u00a2"
    # Not after "$5 million", and not "5 year-over-year".
    r"|(?(money)(?!)|[\s-]?(?:(?:business|trading|calendar|consecutive|straight)\s)?"
    rf"{TIME_WORD}\b(?![\s-](?:over|to|on|end)\b)))?"
)
_AMOUNT_START = (
    rf"(?P<open>\()?(?P<sign>(?<![\w)])[-+\u2013\u2014\u00b1])?(?P<money>(?:{CURRENCY})\s?)?"
    rf"(?P<open2>\()?(?P<sign2>(?<![\w)])[-+])?"
    rf"(?P<number>\d{{1,3}}(?:\s\d{{3}})+(?![\d.,]*\d)|{_DIGITS})"
)
# "430-450", "4/5", "3:1", "2-for-1": more than one number, so not one amount.
_MORE = (
    rf"(?P<more>(?:{_UNIT.replace('?P<scale>', '?:').replace('?P<measure>', '?:')}"
    rf"\s?[-\u2013\u2014]\s?|\s?[/:]\s?|-for-|\s\d+/)(?:(?:{CURRENCY})\s?)?{_DIGITS})*"
)
_AMOUNT_END = (
    # "$(94) million"
    r"(?P<early>\)(?=\s?(?:%|(?:thousand|million|billion|trillion|mln|bln|[mMbB][nN]|mm|MM"
    r"|[kmbKMB])\b)))?"
    rf"{_UNIT}"
    rf"(?P<money2>\s?(?:{CURRENCY}|dollars\b|euros\b|pounds\b)(?!\s?\.?\d))?(?P<close>\))?(?P<plus>\+)?"
    r"(?P<odd>[A-Za-z]\w*)?"
)
_AMOUNT = re.compile(_AMOUNT_START + _MORE + _AMOUNT_END)
_TERM = re.compile(_AMOUNT_START + _AMOUNT_END)  # one figure of a formula
_THOUSANDS_AS_M = re.compile(r"\dMM\b")

# --- written calculations -----------------------------------------------------

_WORKING_COLUMN = re.compile(
    r"\b(?:how|deriv\w*|calculat\w*|comput\w*|formula|workings?|worked|math|arithmetic)\b", re.I
)
_PERIOD_COLUMN = re.compile(r"\b(?:periods?|years?|dates?|fiscal|quarters?|as of|when)\b", re.I)
_ONLY_YEARS = re.compile(rf"\W*(?:FY\s*)?{_YEAR}(?:[^\d]+{_YEAR})*\W*")
_POWER = r"(?:\^|\bto the power(?:\s+of)?\b|\braised to(?:\s+the)?\b)\s*\(?\s*"
_THOUSANDS = re.compile(r"(?<![\d,.])['\u2018\u2019]?000s?\b(?![\d,.]\d)")
_CONSTANTS = [
    re.compile(rf"{_POWER}(\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?)"),
    re.compile(rf"\b(?:minus|less|plus)\s+(1){_NOT_A_UNIT}(?=\s*(?:[),;.=]|$))", re.I),
    re.compile(rf"\)\s*[-\u2013+]\s*(1){_NOT_A_UNIT}"),
    re.compile(
        rf"\b(?:divided|multiplied)\s+by\s+(\d{{1,3}}){_NOT_A_UNIT}(?=\s*(?:[),;.=]|$))", re.I
    ),
    re.compile(rf"\)\s*[/\u00f7]\s*(\d{{1,3}}){_NOT_A_UNIT}(?!\s*[/\u00f7])"),  # an average
    re.compile(rf"[/\u00f7]\s*(360|365|366){_NOT_A_UNIT}"),
    re.compile(rf"(?:[\u00d7]|\bx|\btimes)\s+(100|360|365|366)(?:{_NOT_A_UNIT}|(?=\s?%))"),
]
_OPERATOR = (
    r"(?:[-+\u2013\u00d7\u00f7/^=\u2248]|x(?=\s)"
    r"|(?:minus|plus|times|divided by|multiplied by|to the power(?: of)?)\b)"
)
_OPERAND = (
    rf"(?>(?:{CURRENCY})?\s?{_DIGITS}(?:\s?(?:%|(?:million|billion|thousand|[kmbKMB][nN]?)\b))?)"
)
_FORMULA = re.compile(
    rf"(?:(?<![\w)%])[-+])?\(*{_OPERAND}\)*(?>\s*{_OPERATOR}\s*\(*{_OPERAND}\)*)+"
)
_SURE = re.compile(
    r"[=\u2248^\u00d7\u00f7]|\b(?:divided|multiplied) by\b|to the power|\)\s*[-+/]|[-+/]\s*\("
    r"|[\d)%A-Za-z]\s+\+\s"
)
_LARGE_SHARE = re.compile(
    r"\d(?:[.,]\d+|\d\d)\)?\s*/|/\s*\(?(?:[$\u20ac\u00a3\u00a5]\s?)?(?:\d+[.,]\d|\d{3})"
)


_PER_SHARE = re.compile(
    r"\s*(?:per|a|/)\s?(?:(?:fully|diluted|basic|common|ordinary)\s)*(?:share|unit)\b", re.I
)
_SCALES = {"k": 3, "thousand": 3, "million": 6, "mln": 6, "mn": 6, "mm": 6, "m": 6}
_SCALES |= {"billion": 9, "bln": 9, "bn": 9, "b": 9, "trillion": 12, "tn": 12}
_MONEY_WORDS = {"dollars": "$", "euros": "EUR", "pounds": "GBP"}

_HEDGES = [
    (
        Hedge.UNCLEAR,
        r"(?:not|never|hardly|n't)\s+(?:\w+\s+)?(?:over|above|exceed(?:ed)?|under|below|about"
        r"|(?:more|less|fewer|greater|higher|lower) than)",
    ),
    (Hedge.AT_MOST, r"no (?:more|greater|higher) than|at most|as much as|up to|a maximum of"),
    (Hedge.AT_LEAST, r"no (?:less|fewer|lower) than|at least|a minimum of"),
    (
        Hedge.NEARLY,
        r"nearly|almost|just (?:under|below|shy of|short of)|(?:slightly|a little) (?:under|below"
        r"|less than)",
    ),
    (
        Hedge.OVER,
        r"over|above|(?:more|greater|higher) than|in excess of|exceed(?:s|ed|ing)?|north of"
        r"|upwards of|surpass(?:es|ed|ing)?",
    ),
    (Hedge.UNDER, r"under|below|(?:less|fewer|lower) than|south of"),
    (
        Hedge.ABOUT,
        r"about|around|roughly|approximately|approx\.?|circa|ca?\.|some|close to|near|an estimated"
        r"|in the region of|on the order of",
    ),
]
_HEDGE_BEFORE = [
    (hedge, re.compile(rf"(?:^|(?<=\W))(?:{words})\s+(?:an?\s+|the\s+)?$", re.I))
    for hedge, words in _HEDGES
]
_HEDGE_SIGNS = {
    "~": Hedge.ABOUT,
    "\u2248": Hedge.ABOUT,
    ">": Hedge.OVER,
    "<": Hedge.UNDER,
    "\u2265": Hedge.AT_LEAST,
    "\u2264": Hedge.AT_MOST,
}
_HEDGE_AFTER = [
    (Hedge.AT_LEAST, re.compile(r"\s+or (?:more|above|higher)\b", re.I)),
    (Hedge.AT_MOST, re.compile(r"\s+or (?:less|fewer|below|lower)\b", re.I)),
    (Hedge.ABOUT, re.compile(r"\s+or so\b", re.I)),
]

DIRECTIONS = {
    Direction.UP: r"rose|ris(?:e|es|en|ing)|gr[eo]w(?:s|n|ing|th)?|increas(?:e|es|ed|ing)|up|higher"
    r"|gain(?:s|ed)?|climb(?:s|ed)?|jump(?:s|ed)?|surg(?:e|es|ed)|expan(?:ded|sion)|widened",
    Direction.DOWN: r"fell|fall(?:s|en|ing)?|declin(?:e|es|ed|ing)|decreas(?:e|es|ed|ing)|down"
    r"|lower|lowered|drop(?:s|ped)?|reduc(?:ed?|es|ing|tions?)|slip(?:s|ped)?|shr[aiu]nk|contracted"
    r"|contraction|plunged|slid|tumbled|narrowed|cut",
    Direction.BETTER: r"improv(?:e|es|ed|ing|ements?)|strengthened|better",
    Direction.WORSE: r"worsen(?:s|ed|ing)?|deteriorat(?:ed|ion)|weaken(?:ed|ing)?|worse",
    Direction.UNCLEAR: r"chang(?:e|es|ed)|moved|swung|revers(?:ed|al)|swing",
}
_DIRECTION = re.compile(
    r"(?<![\w-])(?:"
    + "|".join(f"(?P<{direction.name}>{words})" for direction, words in DIRECTIONS.items())
    + r")(?![\w-])",
    re.I,
)
_NEGATED = re.compile(r"(?:\b(?:not|never|no|without)|n't)\s+(?:\w+\s+){0,2}$", re.I)
_CLAUSE_END = re.compile(
    r"[;:()\u2014]|[.!?,]\s|\s\u2013\s|\s-\s|\b(?:while|whereas|but|although|though|despite)\b",
    re.I,
)
_UP_TO = re.compile(
    r"\b(?:was|were|is|are|went|moved|came|climbed|jumped|rose|back)\s+up to\s+$", re.I
)
_LEVEL = re.compile(
    r"\bto\s+(?:(?:an?|about|around|roughly|nearly|almost|some|over|just)\s+){0,2}$", re.I
)
_FORECAST = re.compile(
    r"\b(?:expect\w*|forecast\w*|target\w*|guid(?:ance|ed|es|ing)|will"
    r"|plan(?:s|ned|ning)?(?=\s+(?:to|for|on|a|is|calls)\b))\b",
    re.I,
)
_PAST = re.compile(r"\b(?:was|were|had|came in|reached|rose|fell|grew|totall?ed)\b", re.I)
_AMOUNT_BEFORE_YEAR = re.compile(
    rf"(?:{CURRENCY})\s*$|(?:^|\s)-$"
    r"|\b(?:was|were|totall?ed|numbered|reached|hit|stood at|employed|employs|now|currently)\s+$"
    # "Headcount rose 9% to 2010". But not "grew 9% a year to 2024".
    r"|\d\s?(?:%|percent|per cent)\s+to\s+$"
    r"|\b(?:rose|fell|grew|increased|decreased|declined|dropped|up|down)\s+(?:by|to)\s+$",
    re.I,
)

# --- reading one memo ---------------------------------------------------------


@dataclass(frozen=True)
class _Block:
    """Text that belongs together: a paragraph, a list item, a heading or a table cell."""

    start: int
    end: int
    kind: str  # "text", "heading", "list", "cell" or "label" (a table's names and headings)
    labels: tuple[str, ...] = ()  # for a cell: row name, column heading, top-left cell
    row: str = ""  # for a cell: the words of the other cells in its row
    intro: str = ""  # for a cell: the heading or "...:" line right above its table


_LEAD = 800


def read_memo(text: str) -> Memo:
    clean = _clean(text)
    numbers: list[MemoNumber] = []
    heading = ""
    for block in _blocks(clean):
        found = _read_block(clean, block)
        numbers += [replace(number, heading=heading) for number in found]
        if block.kind == "heading":
            heading = " ".join(clean[block.start : block.end].replace("#", " ").split())

    numbers += _unread(clean, numbers)
    numbers += _counted_in_words(clean, numbers)
    return Memo(
        clean,
        tuple(
            replace(n, id=index, lead=clean[max(0, n.start - _LEAD) : n.start])
            for index, n in enumerate(numbers, 1)
        ),
        _hidden(text),
    )


_COUNTED = re.compile(
    rf"(?<![\w-])(?<!the )(?<!these )(?<!those )(?<!last )(?<!past )(?<!next )(?<!first )(?<!of )"
    rf"(?!one\b){_NUMBER_WORD}(?:[- ](?:and )?{_NUMBER_WORD})*(?![\w-])"
    r"(?!\s+(?:years?|months?|quarters?|weeks?|days?|hours?|minutes?|halves|decades?|times"
    r"|of\s+(?:the|these|those|them|its|our|their|which|whom))\b)"
    r"(?=\s+[a-z])",
    re.I,
)


def _counted_in_words(text: str, numbers: list[MemoNumber]) -> list[MemoNumber]:
    """ "Seven stocks" and "three new customers". Code cannot check them, so it lists them.

    They come after all other numbers, which keep their places. "The two segments" only refers back.
    """
    covered = bytearray(len(text))
    for number in numbers:
        covered[number.start : number.end] = b"\1" * (number.end - number.start)
    return [
        MemoNumber(
            id=0,
            line=text.count("\n", 0, match.start()) + 1,
            text=match[0],
            claim="",
            sentence="",
            skip=NotChecked.IN_WORDS,
            start=match.start(),
            end=match.end(),
        )
        for match in _COUNTED.finditer(text)
        if not any(covered[match.start() : match.end()])
    ]


def _unread(text: str, numbers: list[MemoNumber]) -> list[MemoNumber]:
    """Digits that no rule has read. They come last, as numbers that cannot be proven.

    This should find nothing. It is here so that no number can disappear without a word.
    """
    covered = bytearray(len(text))
    for number in numbers:
        covered[number.start : number.end] = b"\1" * (number.end - number.start)
    missed = []
    for match in re.finditer(r"\d(?:[\d.,]*\d)?", text):
        if any(covered[match.start() : match.end()]):
            continue
        line = text.count("\n", 0, match.start()) + 1
        words = " ".join(text[max(0, match.start() - 40) : match.end() + 40].split())
        missed.append(
            MemoNumber(
                id=0,
                line=line,
                text=match[0],
                claim=words,
                sentence=words,
                problem="no rule reads it",
                start=match.start(),
                end=match.end(),
            )
        )
    return missed


# --- blocks -------------------------------------------------------------------

_HEADING_LINE = re.compile(r"\s{0,3}#{1,6}\s")
_LIST_LINE = re.compile(r"\s*(?:[-+\u2022]\s|\(?(\d{1,3})(?:\.\d{1,3})*[.)]\s)")
_TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*")


def _blocks(text: str) -> Iterator[_Block]:
    lines = [(match.start(), match.end()) for match in re.finditer(r"[^\n]+|(?<=\n)(?=\n)", text)]
    open_from: int | None = None
    kind = "text"
    index = 0

    def has_bar(at: int) -> bool:
        return at < len(lines) and "|" in text[slice(*lines[at])]

    def is_rule(at: int) -> bool:
        return has_bar(at) and _TABLE_RULE.fullmatch(text[slice(*lines[at])]) is not None

    while index < len(lines):
        start, end = lines[index]
        line = text[start:end]
        listed = _LIST_LINE.match(line)
        if listed and listed[1] and open_from is not None and kind == "text":
            # A sentence can wrap at a number: "... which cost\n412. Net income ...".
            listed = listed if listed[1] == "1" else None
        # Text copied out of a report often lacks the "|---|" line below the headings.
        table = has_bar(index) and has_bar(index + 1) and not is_rule(index)
        starts_new = bool(listed) or table or _HEADING_LINE.match(line) or not line.strip()
        if starts_new and open_from is not None:
            yield _Block(open_from, lines[index - 1][1], kind)
            open_from = None
        if table:
            rows = index + 1
            while has_bar(rows):
                rows += 1
            first = index + 2 if is_rule(index + 1) else index + 1
            above = next((text[slice(*at)] for at in lines[index - 1 :: -1] if at[0] < at[1]), "")
            above = "" if index == 0 or not _INTRODUCES.search(above) else above
            yield from _table(text, [lines[index], *lines[first:rows]], above)
            index = rows
            continue
        if _HEADING_LINE.match(line):
            yield _Block(start, end, "heading")
        elif line.strip() and open_from is None:
            open_from, kind = start, "list" if listed else "text"
        index += 1
    if open_from is not None:
        yield _Block(open_from, lines[-1][1], kind)


# "## Results (£000)" or "Results in $000:". Another sentence may be about anything.
_INTRODUCES = re.compile(r"^\s*#|:\s*[*_]*\s*$")


def _table(text: str, rows: list[tuple[int, int]], intro: str) -> Iterator[_Block]:
    def cells(start: int, end: int) -> list[tuple[int, int]]:
        spans = [
            (m.start() + start, m.end() + start) for m in re.finditer(r"[^|]*", text[start:end])
        ]
        # finditer also reports an empty match before each bar.
        spans = [span for i, span in enumerate(spans) if i == 0 or span[0] != spans[i - 1][1]]
        if text[start:end].lstrip().startswith("|"):
            spans = spans[1:]
        if text[start:end].rstrip().endswith("|"):
            spans = spans[:-1]
        return spans

    def read(span: tuple[int, int]) -> str:
        return " ".join(text[slice(*span)].split())

    headings = cells(*rows[0])
    for span in headings:
        yield _Block(*span, "label")
    corner = read(headings[0]) if headings else ""
    for row in rows[1:]:
        columns = cells(*row)
        words = [read(span) for span in columns]
        about = [cell if _is_about(cell) else "" for cell in words]
        for column, span in enumerate(columns):
            if column == 0:
                yield _Block(*span, "label")
                continue
            heading = read(headings[column]) if column < len(headings) else ""
            beside = "; ".join(cell for cell in (*about[1:column], *about[column + 1 :]) if cell)
            yield _Block(*span, "cell", (words[0], heading, corner), beside, intro)


def _is_about(cell: str) -> bool:
    """Whether a cell says what its row is about, such as "2013 to 2015", and gives no amount."""
    return bool(cell) and all(span.skip for span in _spans(cell, _Block(0, len(cell), "text")))


# --- numbers in a block -------------------------------------------------------


@dataclass(frozen=True)
class _Span:
    start: int  # in the block
    end: int
    skip: NotChecked | None = None
    match: re.Match[str] | None = None
    in_formula: bool = False


def _read_block(text: str, block: _Block) -> list[MemoNumber]:
    words = text[block.start : block.end].replace("\n", " ")
    spans = _spans(words, block)
    amounts = [span for span in spans if span.skip is None]
    numbers = []
    for span in spans:
        shown = words[span.start : span.end]
        lead = len(shown) - len(shown.lstrip())
        number = MemoNumber(
            id=0,
            line=text.count("\n", 0, block.start + span.start + lead) + 1,
            text=" ".join(shown.split()),
            claim="",
            sentence="",
            skip=span.skip,
            start=block.start + span.start,
            end=block.start + span.end,
            labels=block.labels,
            row=block.row,
            formula="yes" if span.in_formula else "",
            in_working=span.in_formula and block.kind == "cell",
        )
        if span.skip is None:
            number = _read_amount(number, words, span, block, amounts)
        numbers.append(number)
    numbers = _pair(_share_units(numbers, words, block), words, block)
    numbers = _list_years(numbers, words, block)
    finished: list[MemoNumber] = []
    for start, end in _sentences(words):
        inside = [n for n in numbers[len(finished) :] if n.start - block.start < end]
        sentence = " ".join(words[start:end].split())
        for index, number in enumerate(inside):
            # The nearest numbers on each side that are checked, to see where the words divide.
            before = next((n for n in reversed(inside[:index]) if n.skip is None), None)
            after = next((n for n in inside[index + 1 :] if n.skip is None), None)
            finished.append(
                _add_context(number, (before, after), sentence, words, (start, end), block)
            )
    return finished


def _spans(words: str, block: _Block) -> list[_Span]:
    """Split a block into found numbers, first match first served, in reading order."""
    kind = block.kind
    spans: list[_Span] = []
    taken = bytearray(len(words))

    def add(start: int, end: int, skip: NotChecked) -> None:
        if not any(taken[start:end]):
            taken[start:end] = b"\1" * (end - start)
            spans.append(_Span(start, end, skip))

    def take(pattern: re.Pattern[str], skip: NotChecked) -> None:
        for match in pattern.finditer(words):
            add(*match.span(), skip)

    take(_THOUSANDS, NotChecked.UNIT)
    for match in _LINK.finditer(words):
        if re.search(r"\d", match[0]):
            add(*match.span(), NotChecked.LINK)
    if kind in ("heading", "list"):
        numbering = (_HEADING_NUMBER if kind == "heading" else _LIST_NUMBER).match(words)
        if numbering:
            add(*numbering.span(1), NotChecked.NUMBERING)
    for pattern in _DATES:
        take(pattern, NotChecked.DATE)
    for match in _DURATION.finditer(words):
        if _is_label(match, words):
            add(*match.span(), NotChecked.PERIOD)
    for pattern in _REFERENCES:
        take(pattern, NotChecked.REFERENCE)
    for pattern in _IN_WORDS:
        take(pattern, NotChecked.IN_WORDS)
    for pattern in _CONSTANTS:
        for match in pattern.finditer(words):
            add(*match.span(1), NotChecked.CONSTANT)
    # A table cell holds a figure, even if it is 2024, unless its column is for periods.
    is_period = kind == "cell" and _PERIOD_COLUMN.search(block.labels[1]) is not None
    whole = kind == "cell" and _WORKING_COLUMN.search(block.labels[1]) is not None
    if kind != "cell" or whole or (is_period and _ONLY_YEARS.fullmatch(words)):
        for match in _BARE_YEAR.finditer(words):
            if not _AMOUNT_BEFORE_YEAR.search(_before(words, match.start())):
                add(*match.span(), NotChecked.DATE)
    take(_ORDINAL, NotChecked.RANK)

    gaps = []
    for start, end in _gaps(words, spans):
        formulas = [(start, end)] if whole else _formulas(words, start, end)
        for first, last in formulas:
            spans += _terms(words, first, last)
        edges = [start, *(edge for formula in formulas for edge in formula), end]
        gaps += list(zip(edges[::2], edges[1::2], strict=True))
    for start, end in gaps:
        # Cut at the end, so that an amount cannot run into a date, but let it see what is
        # in front: "5" in "Q3-5" is not a negative number.
        for match in _AMOUNT.finditer(words, start, end):
            # "(39.0% in 2023)" has a bracket that belongs to the sentence.
            opened = match.start("open") >= 0 and match["early"] is None and not match["close"]
            closed = match["close"] and not (match["open"] or match["open2"])
            first = match.end("open") if opened else match.start()
            spans.append(_Span(first, match.start("close") if closed else match.end(), None, match))
    return sorted(_join_ranges(spans, words), key=lambda span: span.start)


def _formulas(words: str, start: int, end: int) -> list[tuple[int, int]]:
    """Where a calculation is written out: "(5,692 - 5,120) / 5,120 = 11.2%".

    "10-15%", "4/5" and "$430-$450 million" are not enough to be one.
    """
    found = []
    for match in _FORMULA.finditer(words, start, end):
        if _SURE.search(match[0]) or _LARGE_SHARE.search(match[0]):
            last = match.end()
            if equals := match[0].rfind("=") + 1:
                last = match.start() + equals  # what follows is an ordinary figure
            found.append((match.start(), last))
    return found


def _terms(words: str, start: int, end: int) -> list[_Span]:
    """The figures of a formula, one by one."""
    # An operator must not be read as a sign, a range or a space between thousands.
    hidden = re.sub(
        rf"(?<=[\w)%])(\s*)({_OPERATOR})(?=\s*[\d(.]|\s*(?:{CURRENCY}))",
        lambda match: match[1] + "|" * len(match[2]),
        words[start:end],
    )
    # Lines up with `words` again. What stands before the formula is not looked at.
    hidden = " " * start + hidden
    spans = []
    for match in _TERM.finditer(hidden, start, end):
        closed = match["close"] and not (match["open"] or match["open2"])
        opened = match.start("open") >= 0 and match["early"] is None and not match["close"]
        first = match.end("open") if opened else match.start()
        last = match.start("close") if closed else match.end()
        spans.append(_Span(first, last, None, match, in_formula=True))
    return spans


_NEAR = 200  # how far around a number to look for the words that belong to it


def _before(words: str, position: int) -> str:
    return words[max(0, position - _NEAR) : position]


def _gaps(words: str, spans: list[_Span]) -> list[tuple[int, int]]:
    gaps, position = [], 0
    for span in sorted(spans, key=lambda span: span.start):
        gaps.append((position, span.start))
        position = span.end
    return [*gaps, (position, len(words))]


def _join_ranges(spans: list[_Span], words: str) -> list[_Span]:
    """Make "$430 to $450 million" one number that cannot be read.

    Not after "from" or a direction word: "rose $5 million to $431 million" is two amounts.
    """
    ordered = sorted(spans, key=lambda span: span.start)
    joined: list[_Span] = []
    for span in ordered:
        last = joined[-1] if joined else None
        if last and last.skip is None and span.skip is None:
            between = words[last.end : span.start]
            before = _before(words, last.start)
            is_range = re.fullmatch(r"\s+to\s+", between) and not (
                re.search(r"\bfrom\s+(?:\w+\s+)?$", before)
                or _DIRECTION.search(_clause_before(before))
            )
            if is_range or (
                re.fullmatch(r"\s+and\s+", between) and re.search(r"\bbetween\s+$", before)
            ):
                joined[-1] = _Span(last.start, span.end)
                continue
        joined.append(span)
    return joined


def _read_amount(
    number: MemoNumber, words: str, span: _Span, block: _Block, amounts: list[_Span]
) -> MemoNumber:
    before, after = _before(words, span.start), words[span.end : span.end + _NEAR]
    if span.in_formula:
        hedge = None  # "rose (5,692 - 5,120) / 5,120": none of the three rose
    else:
        hedge = _hedge(before, after, span.match)
        number = replace(number, direction=_direction(before, after, span, amounts))
    number = replace(number, hedge=hedge)
    if hedge is Hedge.AT_MOST and _UP_TO.search(before):
        number = replace(number, hedge=None)
    if _LEVEL.search(before):
        number = replace(number, direction=None, is_level=True)

    match = span.match
    if match is None or match.groupdict().get("more"):
        return replace(number, problem="it is a range or more than one number")
    # Part of something longer, such as "4.5.1", is not a number of its own.
    glued = re.search(r"\d[.,]?\Z", before) or re.match(r"[.,]?\d", after)
    if match["scale"] == "M" and _THOUSANDS_AS_M.search(words):
        return replace(number, problem="M may mean thousand here, because MM is used as well")
    if glued or match["odd"] or not re.fullmatch(NUMBER, match["number"], re.ASCII):
        return replace(number, problem="its format is unclear")

    value = Decimal(match["number"].replace(",", ""))
    decimals = len(match["number"].partition(".")[2])
    # In a formula, the row "Revenue growth, %" names the result and not the inputs.
    labels = () if span.in_formula else block.labels
    unit, shift = _amount_unit(match, after, labels, block.intro)
    signs = [match[name] for name in ("sign", "sign2") if match[name]]
    brackets = bool(match["open"] or match["open2"]) and bool(match["early"] or match["close"])
    # In a sentence, "(+4.0%)" has one sign, and the brackets are an aside.
    aside = brackets and len(signs) == 1 and block.kind != "cell" and not match["open2"]
    if len(signs) + (brackets and not aside) > 1 or "\u00b1" in signs:
        return replace(number, problem="its sign is unclear")
    # In a table, and after "$", brackets mean a negative number. In a sentence they may be
    # an aside: "Revenue rose (4.5%)". A long dash may be a minus or just a dash.
    in_cell = block.kind == "cell" and not span.in_formula
    alone = in_cell or bool(match["open2"])
    if (brackets and alone) or "-" in signs:
        value = -value
    unclear = (brackets and not alone and not aside) or bool({"\u2013", "\u2014"} & set(signs))
    return replace(
        number,
        value=value.scaleb(-shift),
        decimals=decimals + shift,
        unit=unit,
        sign_unclear=unclear,
    )


_HEADS = re.compile(r"\b(?:heads|headcount|employees|ftes?|customers|people)\b(?!\s+\w)", re.I)


def _amount_unit(
    match: re.Match[str], after: str, labels: tuple[str, ...], intro: str
) -> tuple[Unit, int]:
    """The unit of an amount, and by how many places to shift it (cents, basis points)."""
    measure = re.sub(r"[\s-]", "", (match["measure"] or "").lower())
    scale_word = re.sub(r"[\s-]", "", (match["scale"] or "").lower())
    scale = 10 ** _SCALES[scale_word] if scale_word else None
    money = (match["money"] or match["money2"] or "").strip()
    currency = _MONEY_WORDS.get(money.lower()) or (currency_code(money.upper()) if money else None)

    if measure in ("bps", "bp") or measure.startswith("basis"):
        return Unit(Kind.POINTS, None, 1), 2
    if "point" in measure or "pt" in measure or measure == "pp":
        return Unit(Kind.POINTS, None, 1), 0
    if measure in ("%", "percent", "pct"):
        return Unit(Kind.PERCENT, None, 1), 0
    if measure in ("x", "times"):
        return Unit(Kind.RATIO, None, 1), 0
    if time := re.search(rf"{TIME_WORD}$", measure):
        return Unit(time_kind(time[0]), None, 1), 0
    shift = 2 if measure in ("cent", "cents", "\u00a2") else 0
    if shift:
        currency, scale = currency or "$", 1
    kind = Kind.PER_SHARE if _PER_SHARE.match(after) else Kind.AMOUNT
    if kind is Kind.PER_SHARE:
        return Unit(kind, currency, scale or 1), shift

    if labels:
        row, heading, corner = labels
        corner = "" if _HEADS.search(row) else corner  # "Average heads" are not in £000
        kinds = [found for label in (heading, row) if (found := kind_in(label))]
        if kinds and not currency and kinds[0] is not Kind.COUNT:
            return Unit(kinds[0], None, 1), shift
        if Kind.PER_SHARE in kinds:
            return Unit(Kind.PER_SHARE, currency, 1), shift
        labels = (row, heading, corner)
        stated = [found for label in labels if (found := scale_in(label))]
        named = [found for label in labels if (found := currency_in(label))]
        if is_rate(row) or is_rate(heading):
            stated.insert(0, 1)
        elif not stated and not kinds and not _HEADS.search(row):
            above, money_above = unit_of_line(intro)
            stated += [above] if above else []
            named += [money_above] if money_above else []
        scale = scale or (stated[0] if stated else None)
        currency = currency or (named[0] if named else None)
    return Unit(kind, currency, scale), shift


def _hedge(before: str, after: str, match: re.Match[str] | None) -> Hedge | None:
    """The word that softens a number."""
    if signs := re.search(r"([~\u2248<>\u2264\u2265])\s?$", before):
        return _HEDGE_SIGNS[signs[1]]
    for hedge, pattern in _HEDGE_BEFORE:
        if pattern.search(before):
            return hedge
    if match and match["plus"]:
        return Hedge.AT_LEAST
    return next((hedge for hedge, pattern in _HEDGE_AFTER if pattern.match(after)), None)


def _clause_before(before: str) -> str:
    ends = [match.end() for match in _CLAUSE_END.finditer(before)]
    return before[ends[-1] :] if ends else before


_BEYOND_YEAR = re.compile(
    rf"\s+(above|below)\s+(?:(?:the|its|that|of|in|fiscal|level|figure)\s+){{0,4}}"
    rf"(?:{_YEAR}\b|(?:prior|previous|preceding) year)",
    re.I,
)


def _direction(before: str, after: str, span: _Span, amounts: list[_Span]) -> Direction | None:
    """Whether the words around a number say up or down."""
    clause = _clause_before(before)
    earlier = None
    for match in _DIRECTION.finditer(clause):
        earlier = Direction[match.lastgroup or ""]
        if _NEGATED.search(clause[: match.start()]):
            earlier = Direction.UNCLEAR

    # "a 5% decline", "5% organic growth", "4.5% higher", but not "13% of revenue growth".
    later = None
    ahead = re.match(r"\s+(?:(?!of|in|on|to|and|from|as|while|with|for|by)[\w-]+\s+){0,2}", after)
    if ahead:
        for start in range(ahead.end() + 1):
            match = _DIRECTION.match(after, start)
            if match and after[start - 1 : start].isspace():
                later = Direction[match.lastgroup or ""]
                break
        reach = range(span.end, span.end + ahead.end())
        if later and any(amount.start in reach for amount in amounts):
            later = None
    if beyond := _BEYOND_YEAR.match(after):  # "58% above 2010"
        later = later or (Direction.UP if beyond[1].lower() == "above" else Direction.DOWN)
    if earlier and later and earlier is not later:
        return Direction.UNCLEAR
    return later or earlier


def _share_units(numbers: list[MemoNumber], words: str, block: _Block) -> list[MemoNumber]:
    """Read "from $412.6 to $431.0 million" and "$4 and $5 million" with one unit for both."""
    shared = list(numbers)
    for index in range(len(shared) - 2, -1, -1):
        first, second = shared[index], shared[index + 1]
        between = words[first.end - block.start : second.start - block.start]
        if first.value is None or second.value is None:
            continue
        from_to = re.fullmatch(r"\s+to\s+(?:\w+\s+)?", between) and re.search(
            r"\bfrom\s+$", _before(words, first.start - block.start)
        )
        # "$278.5 and $119.4 million", but not "$5 and 3%" or "5 people and $3 million".
        both_money = first.unit.currency and first.unit.currency == second.unit.currency
        # Nor "$431,000 and $5 million".
        alike = both_money and abs(first.value) < 1000 * abs(second.value)
        listed = alike and re.fullmatch(r"\s*,\s*(?:and\s+)?|\s+and\s+", between)
        if not from_to and not listed:
            continue
        plain = first.unit.kind is Kind.AMOUNT and first.unit.scale is None
        if plain and second.unit.kind is Kind.AMOUNT and second.unit.scale:
            if bool(first.unit.currency) == bool(second.unit.currency):
                unit = replace(first.unit, scale=second.unit.scale)
                shared[index] = replace(first, unit=unit)
        elif plain and second.unit.kind in PERCENT_KINDS | TIME_KINDS and not first.unit.currency:
            shared[index] = replace(first, unit=second.unit)
    return shared


_FROM_TO = re.compile(
    r"(?:\s+(?:in|for|during|at|as of|on)\s+[^.;]{1,40}?"
    r"|\s+(?:a|one) year (?:earlier|before|ago))?,?"
    r"\s+to\s+(?:(?:about|around|nearly|almost|just|over|under|roughly)\s+){0,2}",
    re.I,
)
_TO_FROM = re.compile(
    r"(?:\s+(?:in|for|during|at|as of|on)\s+[^.;]{1,40}?)?,?\s+(?:(?P<move>[a-z]+)\s+)?from\s+"
    r"(?:(?:about|around|nearly|almost|just|over|under|roughly)\s+){0,2}",
    re.I,
)


def _pair(numbers: list[MemoNumber], words: str, block: _Block) -> list[MemoNumber]:
    """Find "rose from $4 million to $5 million", and say so if the two contradict the verb."""
    paired = list(numbers)
    for index, second in enumerate(numbers):
        before = [i for i in range(index) if numbers[i].skip is None]
        if second.skip is not None or not before or second.formula:
            continue
        first = numbers[before[-1]]
        between = words[first.end - block.start : second.start - block.start]
        lead = _clause_before(_before(words, first.start - block.start))
        if _FROM_TO.fullmatch(between) and re.search(r"\bfrom\s+(?:\w+\s+){0,2}$", lead, re.I):
            start, end, verb = first, second, lead
        elif (back := _TO_FROM.fullmatch(between)) and (
            _DIRECTION.fullmatch(back["move"]) if back["move"] else first.is_level
        ):
            start, end, verb = second, first, back["move"] or lead
        else:
            continue
        clash = _clash(start, end, verb)
        for at in (before[-1], index):
            paired[at] = replace(paired[at], is_paired=True, clash=clash or paired[at].clash)
        # By position, because the numbers have no ids yet.
        paired[index if end is second else before[-1]] = replace(
            paired[index if end is second else before[-1]], moved_from=start.start
        )
    return paired


def _clash(start: MemoNumber, end: MemoNumber, verb: str) -> str:
    moves = [match.lastgroup for match in _DIRECTION.finditer(verb)]
    known = [n.value * (n.unit.scale or 1) for n in (start, end) if n.value is not None]
    if not moves or len(known) < 2 or start.unit != end.unit or min(known) < 0:
        return ""
    wrong = {"UP": known[1] <= known[0], "DOWN": known[1] >= known[0]}.get(moves[-1] or "", False)
    way = "rise" if moves[-1] == "UP" else "fall"
    return f"the memo says {way}, but goes from {start.text} to {end.text}." if wrong else ""


_YEARS_LISTED = re.compile(rf"{_YEAR}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){_YEAR})+")
_AMOUNTS_JOINED = re.compile(r"\s*,\s*(?:and\s+)?|\s+and\s+")


def _list_years(numbers: list[MemoNumber], words: str, block: _Block) -> list[MemoNumber]:
    """Give each of "$5 and $4 million in 2024 and 2023" its year, if there are as many."""
    listed = list(numbers)
    for start, end in _sentences(words):
        years = [m for m in _YEARS_LISTED.finditer(words, start, end)]
        inside = [
            i
            for i, n in enumerate(numbers)
            if n.skip is None and start <= n.start - block.start < end
        ]
        if len(years) != 1 or len(inside) < 2 or block.kind == "cell":
            continue
        gaps = [
            words[numbers[a].end - block.start : numbers[b].start - block.start]
            for a, b in itertools.pairwise(inside)
        ]
        found = re.findall(_YEAR, years[0][0])
        if len(found) != len(inside) or not all(_AMOUNTS_JOINED.fullmatch(gap) for gap in gaps):
            continue
        for i, year in zip(inside, found, strict=True):
            listed[i] = replace(listed[i], listed_year=int(year))
    return listed


# --- the words around a number ------------------------------------------------

_ABBREVIATIONS = re.compile(
    r"\b(?:approx|vs|no|pp?|fig|inc|co|corp|ltd|st|dr|mr|ms|u\.s|u\.k|e\.g|i\.e|c|ca|est|incl|excl"
    r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.$",
    re.I,
)
_SENTENCE_END = re.compile(r"[.!?][\"'\u201d\u2019)\]]*(?=\s+\S)")


def _sentences(words: str) -> list[tuple[int, int]]:
    sentences = []
    start = 0
    for match in _SENTENCE_END.finditer(words):
        following = words[match.end() : match.end() + _NEAR].lstrip()
        dot = match.start() + 1
        if _ABBREVIATIONS.search(words[max(0, dot - 20) : dot]) or following[:1].islower():
            continue
        sentences.append((start, match.end()))
        start = match.end()
    return [*sentences, (start, len(words))]


def _add_context(
    number: MemoNumber,
    beside: tuple[MemoNumber | None, MemoNumber | None],
    sentence: str,
    words: str,
    span: tuple[int, int],
    block: _Block,
) -> MemoNumber:
    """Add the sentence at `span`, and the part of it that is about this number."""
    offset, (_, end) = block.start, span
    claim = _snippet(number, beside, words, span, offset)
    near = ""
    if number.formula:
        near = _between_operators(words, number.start - offset, number.end - offset)
    if block.kind == "cell":
        row, heading, corner = block.labels
        name = ", ".join(label for label in (row, heading) if label)
        whole = f"{name}: {sentence}" if name else sentence
        prefix = f"{corner}: " if corner else ""
        sentence = f"{prefix}{whole}"
        # In a formula, the words next to a figure say which of several it is.
        claim = f"{name}: {near}" if number.formula and name else whole
    return replace(
        number,
        sentence=sentence,
        claim=claim,
        formula=near,
        after=" ".join(words[number.end - offset : end].split()) if block.kind != "cell" else "",
        may_be_forecast=_is_forecast(claim),
    )


def _is_forecast(claim: str) -> bool:
    """Whether the words of this very number look ahead. "Pension plan assets were" do not."""
    word = _FORECAST.search(claim)
    return word is not None and not _PAST.search(claim[word.end() :])


def _between_operators(words: str, start: int, end: int) -> str:
    """The words of a formula next to one figure: "9,402 assets" in "6,129 / 9,402 assets"."""
    before = re.split(r"[-+/|()=^\u00d7\u00f7\u2013]|\d", _before(words, start))[-1]
    after = re.split(r"[-+/|()=^\u00d7\u00f7\u2013]|\d", words[end : end + _NEAR])[0]
    return " ".join(f"{before}{words[start:end]}{after}".split())


_JOINING = re.compile(
    r"(?:[\s,;:.)\u2014\u2013-]+|(?:and|but|while|whereas|with|although|though|as)\b)+", re.I
)
_JOINT = re.compile(r"[;\u2014]|,?\s+(?:while|whereas|but|although|though)\b|,\s+and\b", re.I)


def _snippet(
    number: MemoNumber,
    beside: tuple[MemoNumber | None, MemoNumber | None],
    words: str,
    span: tuple[int, int],
    offset: int,
) -> str:
    """The part of the sentence about one number: "Revenue rose 4.5%"."""
    (before, after), (start, end) = beside, span
    at, stop = number.start - offset, number.end - offset

    begin = _tail(words, before.end - offset, at) if before else start
    begin = max([begin, *(m.start() for m in _JOINT.finditer(words, begin, at))])
    if joining := _JOINING.match(words, begin, at):
        begin = joining.end()
    finish = _tail(words, stop, after.start - offset) if after else end
    if finish == end and (cut := _TAIL_END.search(words, stop, end)):
        finish = cut.start()
    text = " ".join(words[begin:finish].split())
    return re.sub(r"[.;:,!?]+$", "", re.sub(r"^#+\s*", "", text))


# Where the words about one number stop. The second set only counts if another number follows:
# "$5 million for the year" is about one number, "2 million shares for $5 million" about two.
_TAIL_END = re.compile(rf"{_JOINT.pattern}|,\s|\s\(", re.I)
_NEXT_BEGINS = re.compile(
    rf"{_TAIL_END.pattern}|\)|\s(?:to|from|at|and|or|for|compared|versus|vs\.?|with|by|of which)\b",
    re.I,
)


# "$90 million at the start of 2011 to $71 million": the date belongs to the 90.
_ITS_DATE = re.compile(
    r"\s(?:at|in|for|during|as of|on)\s+(?:(?:the|fiscal|year|end|start|beginning|close|of|first"
    r"|second|third|fourth|quarter|half|three|six|nine|months|ended)\s+){0,7}"
    rf"(?:{_MONTH}\s+(?:{_DAY},?\s+)?)?{_YEAR}\b",
    re.I,
)


def _tail(words: str, start: int, next_number: int) -> int:
    """The end of the words that follow one number and still belong to it."""
    if dated := _ITS_DATE.match(words, start, next_number):
        start = dated.end()
    cut = _NEXT_BEGINS.search(words, start, next_number)
    return cut.start() if cut else start


# --- what a number's meaning rests on -----------------------------------------


@dataclass(frozen=True)
class Context:
    """All the words that can change what a number means. Two equal ones mean the same.

    A sentence such as "Eastfield is not in these totals" can be worded in any way and stand
    anywhere near the number. So any change of wording in its section counts. Other figures of the
    section count only in the sentence itself and in the ones next to it.
    """

    text: str
    position: int  # among the numbers of its sentence
    sentence: str  # or its row, in a table
    beside: tuple[str, str]  # the sentences before and after
    labels: tuple[str, ...]
    headings: tuple[str, ...]  # all that it stands under
    section: str  # everything under the same heading, without its figures
    whole: tuple[str, ...]  # the title, the opening, and what may be about the whole memo


# Words that can limit or define figures elsewhere in the memo. One too many only costs a question.
_LIMITS = (
    r"exclud\w*|omit\w*|le(?:ft|aves?|aving) (?:\w+ ){0,6}out"
    r"|(?:not|never) (?:\w+ )?(?:includ\w*|in any|part of|count\w*)"
    r"|unless|otherwise|throughout|everything|elsewhere|restat\w*|reclass\w*|basis|defin\w*"
    r"|currency|provisional|unaudited|in (?:thousands|millions)"
    r"|th(?:is|e) (?:report|note|memo|paper|update|review|pack|summary|commentary|document)"
    r"|(?:every|each|any) (?:\w+ )?(?:figure|amount|number|comparison|variance|total|line)"
    r"|(?:all|any|these|those|our|the) (?:\w+ )?"
    r"(?:figures|amounts|numbers|comparisons|variances|percentages|totals|lines)"
)
_LIMITS_ALL = re.compile(rf"\b(?:{_LIMITS})\b", re.I)
_MAY_LIMIT_ALL = re.compile(
    rf"\b(?:{_LIMITS}|above|below|only|every|each|all|any|these|those|except|apart from|without"
    r"|includ\w*|adjusted|covers?|refers?|relates?|compar\w*|measured|against|versus|estimate\w*"
    r"|budget|plan|forecast|re-?forecast|last year|prior year|year[- ]to[- ]date)\b",
    re.I,
)


def contexts(memo: Memo) -> dict[int, Context]:
    """What each checked number's meaning rests on, by its id."""
    text = memo.text
    starts = [number.start for number in memo.checked]

    def words(start: int, end: int) -> str:
        return " ".join(text[start:end].split())

    def without_figures(start: int, end: int) -> str:
        return re.sub(r"\d[\d,.]*", "#", words(start, end))

    blocks = [block for block in _blocks(text) if text[block.start : block.end].strip()]
    chain: dict[int, str] = {}
    headings: list[tuple[str, ...]] = []  # above each section
    opened: list[int] = []  # where each section starts
    pieces: list[tuple[int, int, int]] = []  # sentences outside tables, with their section
    for block in blocks:
        if block.kind == "heading" or not opened:
            if block.kind == "heading":
                line = words(block.start, block.end)
                level = len(line) - len(line.lstrip("#"))
                chain = {at: name for at, name in chain.items() if at < level} | {level: line}
            headings.append(tuple(chain.values()))
            opened.append(block.start)
        if block.kind in ("text", "list", "heading"):
            inside = text[block.start : block.end].replace("\n", " ")
            pieces += [
                (block.start + start, block.start + end, len(opened) - 1)
                for start, end in _sentences(inside)
            ]
    ends = [*opened[1:], len(text)]
    heading_lines = [(block.start, block.end) for block in blocks if block.kind == "heading"]

    whole = []
    for index, (start, end, section) in enumerate(pieces):
        sentence = words(start, end)
        silent = not any(start <= at < end for at in starts)
        if index and any(a <= start < b for a, b in heading_lines):
            continue  # a heading counts for its own section
        if index == 0 or (silent and (section == 0 or _MAY_LIMIT_ALL.search(sentence))):
            whole.append(sentence)
        elif _LIMITS_ALL.search(sentence):
            whole.append(without_figures(start, end))

    found = {}
    for number in memo.checked:
        section = max(i for i, at in enumerate(opened) if at <= number.start)
        beside = ("", "")
        if number.labels:
            start = text.rfind("\n", 0, number.start) + 1
            end = text.find("\n", number.start)
            end = len(text) if end < 0 else end
        else:
            index = next((i for i, (a, b, _) in enumerate(pieces) if a <= number.start < b), None)
            start, end = pieces[index][:2] if index is not None else (number.start, number.end)
            near = [
                words(*pieces[i][:2])
                if index is not None and 0 <= i < len(pieces) and pieces[i][2] == section
                else ""
                for i in ((index or 0) - 1, (index or 0) + 1)
            ]
            beside = (near[0], near[1])
        found[number.id] = Context(
            text=number.text,
            position=sum(start <= other < number.start for other in starts),
            sentence=words(start, end),
            beside=(beside[0].casefold(), beside[1].casefold()),
            labels=number.labels,
            headings=tuple(name.casefold() for name in headings[section]),
            section=without_figures(opened[section], ends[section]).casefold(),
            whole=tuple(sentence.casefold() for sentence in whole),
        )
    return found
