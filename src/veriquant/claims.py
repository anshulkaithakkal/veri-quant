"""Claims to check, and the labels that say which of them are true.

A claim is something that was measured and the number someone wrote for it. Its label is a separate
type in a separate file, so code that checks claims never holds the answer.

FinQA supplies the first set. A true claim is a question with FinQA's answer. A false
one is the same question answered with one number taken from the cell next to the
right one: a real number from the report, in the wrong place.
"""

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any

from veriquant import baseline
from veriquant.data import Example, Gold
from veriquant.dsl import (
    ARITHMETIC,
    DSLError,
    Step,
    Table,
    Value,
    execute,
    parse_cell,
    parse_number,
    resolve_arg,
    split_steps,
)
from veriquant.evaluate import wilson
from veriquant.verify import cross_check, same_answer, verify

DECIMALS = 5  # FinQA rounds its answers to this many places
# FinQA lost the backslash of "\u2013" and "\u2014", so a dash in an empty cell reads as a year.
DASHES = ("2013", "2014")


@dataclass(frozen=True)
class Claim:
    """Everything a checker may see. Never add anything here that hints at the label.

    `measure` must not contain `value`. A prompt that looks the number up is built from
    the measure alone: a model that sees the claimed number can go and find a cell that
    matches the mistake.
    """

    id: str
    source: str  # where to check it: a FinQA question id, or a file
    measure: str  # what is being measured, with its period and unit; a question for FinQA
    value: str  # the number as written, because its digits say how precise it is


class Truth(StrEnum):
    TRUE = "true"
    FALSE = "false"
    UNCLEAR = "unclear"  # judges disagree, or the source does not settle it


class Mistake(StrEnum):
    WRONG_ROW = "wrong_row"
    WRONG_YEAR = "wrong_year"
    WRONG_COLUMN = "wrong_column"
    OTHER = "other"


@dataclass(frozen=True)
class Label:
    """The answer key for one claim. For scoring only."""

    id: str
    truth: Truth
    mistake: Mistake | None = None
    correct: str = ""  # the right number, for a false claim
    note: str = ""


class Skip(StrEnum):
    """Why a question gave no claim, from the earliest obstacle to the latest."""

    YES_NO = "yes_no_answer"
    NO_NUMBERS = "program_has_no_numbers"
    NOT_IN_TABLE = "number_not_in_table"
    REPEATED = "number_repeated_in_table"
    NO_NEIGHBOUR = "no_usable_neighbour"
    TOO_CLOSE = "too_close_to_the_answer"


# --- comparing a computed value with a written one ----------------------------


def rounds_to(value: Value, written: str) -> bool:
    """The strict rule: `value`, rounded to the digits shown, is the written number.

    The unit must match: 0.054 is "5.4%" and "0.054", but never "5.4". The sign must
    match too. A value exactly halfway may round either way.
    """
    if isinstance(value, str) or written in ("yes", "no"):
        return value == written
    if not math.isfinite(value):
        return False
    digits = written.removesuffix("%")
    shown = value * 100 if written.endswith("%") else value
    half_a_digit = 0.5 * 10.0 ** -len(digits.partition(".")[2])
    # The last term only absorbs floating point noise.
    slack = 1e-12 * max(1.0, abs(shown))
    return abs(shown - parse_number(digits)) <= half_a_digit + slack


def write_number(value: float) -> str:
    """Write a number the way FinQA rounds it, without trailing zeros."""
    text = f"{value:.{DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def within_one_percent(value: Value, claim: Claim) -> bool:
    """The loose rule VeriQuant 0.1.1 scores with. Percentages may also be off by 100x."""
    return same_answer(value, parse_number(claim.value), claim.measure)


def as_written(value: Value, claim: Claim) -> bool:
    return rounds_to(value, claim.value)


Rule = Callable[[Value, Claim], bool]
RULES: dict[str, Rule] = {"loose": within_one_percent, "strict": as_written}


class Finding(StrEnum):
    """What a checker says about a claim."""

    PROVEN = "proven"
    WRONG = "wrong"
    CANT_PROVE = "cant_prove"


def compare(value: Value | None, claim: Claim, rule: Rule) -> Finding:
    """Judge a claim by the value a checker worked out, or None if it has none."""
    # "yes" is no evidence for or against a number.
    if value is None or isinstance(value, str) != (claim.value in ("yes", "no")):
        return Finding.CANT_PROVE
    return Finding.PROVEN if rule(value, claim) else Finding.WRONG


# --- building claims from FinQA -----------------------------------------------

_DATE_WORDS = re.compile(
    r"\b(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec|january|february|march|april"
    r"|august|september|october|november|december|as|of|at|for|the|fiscal|years?|months"
    r"|three|six|nine|twelve|ended|ending|fy)\b"
)
_ENDS_IN_YEAR = re.compile(r"(.*?)((?:19|20)\d\d)")


def _year(heading: str) -> str | None:
    """The year of a heading that is only a year or a date, such as "december 31 , 2015"."""
    match = _ENDS_IN_YEAR.fullmatch(heading.strip().lower())
    if match is None or re.search(r"[^\d\s/.,]", _DATE_WORDS.sub("", match[1])):
        return None
    return match[2]


def _printed(text: str) -> tuple[float, bool] | None:
    """The number a cell or argument shows, and whether it is a percentage."""
    text = text.split("(")[0].strip()
    try:
        return parse_cell(text.removesuffix("%")), text.endswith("%")
    except DSLError:
        return None


def _name(text: str) -> str:
    return " ".join(text.lower().split())


@dataclass(frozen=True)
class _Swap:
    mistake: Mistake
    program: str
    note: str


def _arguments(steps: Sequence[Step]) -> tuple[list[float], set[float]]:
    """The size of every number the program copies from the report, and of its constants."""
    copied: dict[float, None] = {}  # a set would not keep the order
    constants = set()
    for op, args in steps:
        for arg in args if op in ARITHMETIC else ():
            if arg.startswith("const_"):
                constants.add(abs(resolve_arg(arg, ())))
            elif not arg.startswith("#") and (printed := _printed(arg)):
                copied[abs(printed[0])] = None
    return list(copied), constants


def _replace(steps: Sequence[Step], old: float, new: float) -> str:
    """Rewrite the program with one number changed everywhere it is used.

    Someone who reads the wrong cell uses that number throughout, so a growth rate
    gets the same wrong base in both steps.
    """

    def swap(arg: str) -> str:
        if arg.startswith(("#", "const_")):
            return arg
        printed = _printed(arg)
        if printed is None or abs(printed[0]) != abs(old):
            return arg
        # A program may write the cell -7922 as 7922. Keep whichever sign it chose.
        value = new if printed[0] == old else -new
        return format(Decimal(repr(value)), "f") + "%" * printed[1]

    return ", ".join(
        f"{op}({swap(first)}, {swap(second)})" if op in ARITHMETIC else f"{op}({first}, {second})"
        for op, (first, second) in steps
    )


def _swaps(steps: Sequence[Step], table: Table, across: bool) -> tuple[list[_Swap], Skip | None]:
    """Every way to misread one number as the cell beside it (`across`) or above or below it."""
    numbers, constants = _arguments(steps)
    if not numbers:
        return [], Skip.NO_NUMBERS
    used = constants.union(numbers)
    furthest = [Skip.NOT_IN_TABLE]
    swaps = []
    for number in numbers:
        places = [
            (r, c)
            for r, row in enumerate(table)
            for c, cell in enumerate(row)
            if (printed := _printed(cell)) and abs(printed[0]) == number
        ]
        if len(places) != 1:
            furthest.append(Skip.REPEATED if places else Skip.NOT_IN_TABLE)
            continue
        row, column = places[0]
        if row == 0 or column == 0:  # a heading or a row name, not a figure
            continue
        furthest.append(Skip.NO_NEIGHBOUR)
        for step in (-1, 1):
            r, c = (row, column + step) if across else (row + step, column)
            swap = _swap_cells(steps, table, (row, column), (r, c), used)
            if swap:
                swaps.append(swap)
    order = list(Skip)
    return swaps, None if swaps else max(furthest, key=order.index)


def _swap_cells(
    steps: Sequence[Step],
    table: Table,
    right: tuple[int, int],
    wrong: tuple[int, int],
    used: set[float],
) -> _Swap | None:
    """Misread `right` as `wrong`, or None where that would not be a clear mistake."""
    (row, column), (r, c) = right, wrong
    if not (1 <= r < len(table) and 1 <= c < len(table[r])):
        return None
    old, new = _printed(table[row][column]), _printed(table[r][c])
    if old is None or new is None or table[r][c].strip() in DASHES:
        return None
    # A dollar amount beside a percentage is not a slip anyone would make. A number the
    # program already uses would compare a figure with itself.
    if new[1] != old[1] or abs(new[0]) in used:
        return None

    head = table[0]
    names = (
        (_name(head[column]), _name(head[c]))
        if r == row and max(column, c) < len(head)
        else (_name(table[row][0]), _name(table[r][0]))
    )
    # Two rows with the same name, or none, leave it open which one the question means.
    if names[0] == names[1] or not all(names):
        return None
    if r != row:
        mistake = Mistake.WRONG_ROW
    else:
        years = _year(names[0]), _year(names[1])
        only_years = None not in years and years[0] != years[1]
        mistake = Mistake.WRONG_YEAR if only_years else Mistake.WRONG_COLUMN
    note = f"used {table[r][c]!r} ({names[1]}) for {table[row][column]!r} ({names[0]})"
    return _Swap(mistake, _replace(steps, old[0], new[0]), note)


def _claim(example: Example, value: str) -> Claim:
    # Hashed, so that an id says nothing about how the claim was made.
    text = f"{example.id}\n{example.question}\n{value}"
    return Claim(
        hashlib.sha256(text.encode()).hexdigest()[:12], example.id, example.question, value
    )


def _false_value(swap: _Swap, example: Example, truth: float) -> str | None:
    """The swapped program's answer, or None if it cannot be told from the true one."""
    try:
        value = execute(swap.program, example.table)
    except DSLError:
        return None
    if isinstance(value, str) or not math.isfinite(value):
        return None
    written = write_number(value)
    # Stricter than scoring: 100x and the opposite sign also count as the same answer here,
    # because a reader could defend them.
    if same_answer(abs(value), abs(truth), "%") or rounds_to(truth, written):
        return None
    return written


def build(
    examples: Iterable[Example], gold: dict[str, Gold]
) -> tuple[list[Claim], list[Label], dict[str, Any]]:
    """Make one true claim per question, and up to one false claim of each kind.

    Returns the claims, their labels, and the count of each kind and skip reason.
    """
    claims: list[Claim] = []
    labels: list[Label] = []
    made: dict[str, Counter[str]] = {"true": Counter(), "row": Counter(), "column": Counter()}
    skipped: dict[str, Counter[str]] = {kind: Counter() for kind in made}
    dropped = 0
    questions = 0

    for example in examples:
        questions += 1
        answer = gold[example.id].exe_ans
        if isinstance(answer, str):
            for counts in skipped.values():
                counts[Skip.YES_NO] += 1
            continue
        steps = split_steps(gold[example.id].program)
        correct = write_number(answer)
        claims.append(_claim(example, correct))
        labels.append(Label(claims[-1].id, Truth.TRUE))
        made["true"]["true"] += 1

        for kind in ("row", "column"):
            swaps, reason = _swaps(steps, example.table, across=kind == "column")
            usable = [(s, v) for s in swaps if (v := _false_value(s, example, answer))]
            dropped += len(swaps) - len(usable)
            if not usable:
                skipped[kind][reason or Skip.TOO_CLOSE] += 1
                continue
            swap, value = min(usable, key=lambda pair: _order(f"{example.id}:{pair[0].program}"))
            claims.append(_claim(example, value))
            labels.append(Label(claims[-1].id, Truth.FALSE, swap.mistake, correct, swap.note))
            made[kind][swap.mistake] += 1

    # In id order, so that a claim's position says nothing either.
    claims.sort(key=lambda claim: claim.id)
    labels.sort(key=lambda label: label.id)
    counts = {
        "questions": questions,
        **{
            kind: {
                "claims": made[kind].total(),
                "by_label": dict(sorted(made[kind].items())),
                "skipped": dict(sorted(skipped[kind].items())),
            }
            for kind in made
        },
        "swaps_dropped_as_too_close": dropped,
    }
    return claims, labels, counts


def _order(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --- scoring ------------------------------------------------------------------

SHARES = (0.05, 0.10, 0.50)  # how many claims might be false in real use; nobody knows


def groups(claims: Iterable[Claim], labels: Iterable[Label]) -> dict[str, set[str]]:
    """The claim ids to score together. Unclear labels are in no group."""
    sources = {claim.id: claim.source for claim in claims}
    labels = [label for label in labels if label.id in sources]
    true = {label.id for label in labels if label.truth is Truth.TRUE}
    false = {label.id for label in labels if label.truth is Truth.FALSE}
    contested = {sources[claim_id] for claim_id in false}
    mistakes = {
        mistake: {label.id for label in labels if label.mistake is mistake} for mistake in Mistake
    }
    return {
        "true": true,
        # The fair comparison with the false claims, which come from these questions only.
        "true_beside_a_false_one": {i for i in true if sources[i] in contested},
        "false": false,
        **{mistake.value: ids for mistake, ids in mistakes.items() if ids},
    }


def score(findings: Mapping[str, Finding], by_group: Mapping[str, set[str]]) -> dict[str, Any]:
    """Count each finding in each group, with 95% intervals. Works for any checker."""
    scores: dict[str, Any] = {}
    for group, ids in by_group.items():
        counts = Counter(findings[claim_id] for claim_id in ids)
        scores[group] = {"claims": len(ids)}
        for finding in Finding:
            low, high = wilson(counts[finding], len(ids))
            rate = counts[finding] / len(ids) if ids else None
            scores[group][finding.value] = {
                "count": counts[finding],
                "rate": rate,
                "low": low,
                "high": high,
            }
    return scores


def flag_precision(
    scores: Mapping[str, Any], true: str = "true"
) -> dict[str, dict[str, float | None]]:
    """How often a "wrong" flag would be right, if a given share of claims were false.

    The range takes both intervals at their worst and then at their best, so it is
    wider than a 95% interval.
    """
    caught, alarm = scores["false"]["wrong"], scores[true]["wrong"]

    def precision(share: float, caught: float | None, alarm: float | None) -> float | None:
        if caught is None or alarm is None:
            return None
        right, wrong = share * caught, (1 - share) * alarm
        return right / (right + wrong) if right + wrong else None

    return {
        f"{share:.0%}": {
            "value": precision(share, caught["rate"], alarm["rate"]),
            "low": precision(share, caught["low"], alarm["high"]),
            "high": precision(share, caught["high"], alarm["low"]),
        }
        for share in SHARES
    }


def answer_today(example: Example, prediction: Mapping[str, Any]) -> Value | None:
    """What version 0.1.1 answers with every check on, or None if it declines."""
    direct = baseline.to_value(prediction["direct"])
    verdict = verify(prediction["program"], example)
    return cross_check(verdict, direct, example.question).value


class Cause(StrEnum):
    """Why a true claim was marked wrong. Somebody has to read the report to say."""

    BAD_ANSWER = "bad_finqa_answer"
    UNIT_OR_SIGN = "unit_or_sign"
    WRONG_ROW = "wrong_row"
    WRONG_YEAR = "wrong_year"
    OTHER_FIGURE = "other_wrong_figure"
    OTHER = "other"


NOT_REALLY_FALSE = "true_without_bad_answers"


def score_today(
    claims: Iterable[Claim],
    labels: Iterable[Label],
    examples: Iterable[Example],
    predictions: Iterable[Mapping[str, Any]],
    causes: Mapping[str, Cause],
) -> dict[str, Any]:
    """Score version 0.1.1 from saved replies. Needs no API key, so anyone can repeat it."""
    claims = list(claims)
    by_id = {example.id: example for example in examples}
    answers = {p["id"]: answer_today(by_id[p["id"]], p) for p in predictions}
    answered = [claim for claim in claims if claim.source in answers]
    by_group = groups(answered, labels)
    bad = {claim_id for claim_id, cause in causes.items() if cause is Cause.BAD_ANSWER}
    by_group[NOT_REALLY_FALSE] = by_group["true"] - bad

    results: dict[str, Any] = {
        "questions": len(answers),
        "claims": len(answered),
        "claims_without_a_reply": len(claims) - len(answered),
        "rules": {},
    }
    for name, rule in RULES.items():
        findings = {c.id: compare(answers[c.source], c, rule) for c in answered}
        scores = score(findings, by_group)
        alarms = {i for i in by_group["true"] if findings[i] is Finding.WRONG}
        tally = Counter(causes[i].value if i in causes else "not_read" for i in alarms)
        results["rules"][name] = {
            "scores": scores,
            "flag_precision": flag_precision(scores),
            "flag_precision_without_bad_answers": flag_precision(scores, NOT_REALLY_FALSE),
            "false_alarm_causes": dict(sorted(tally.items())),
        }
    return results


GROUP_NAMES = {
    "true": "True",
    NOT_REALLY_FALSE: "True, minus FinQA answers judged wrong",
    "true_beside_a_false_one": "True, question also has a false claim",
    "false": "False, all",
    "wrong_row": "False, wrong row",
    "wrong_year": "False, wrong year",
    "wrong_column": "False, wrong column",
    "other": "False, other mistake",
}


def scores_table(scores: Mapping[str, Any]) -> str:
    def cell(result: Mapping[str, Any]) -> str:
        if result["rate"] is None:
            return "0"
        interval = f"{result['low']:.1%} to {result['high']:.1%}"
        return f"{result['count']} = {result['rate']:.1%} ({interval})"

    lines = [
        "| Claims | Number | Marked proven | Marked wrong | Can't prove |",
        "|---|---|---|---|---|",
    ]
    for group, name in GROUP_NAMES.items():
        if group in scores:
            cells = " | ".join(cell(scores[group][finding.value]) for finding in Finding)
            lines.append(f"| {name} | {scores[group]['claims']} | {cells} |")
    return "\n".join(lines)


def precision_table(results: Mapping[str, Any]) -> str:
    columns = {
        "All true claims": results["flag_precision"],
        "Minus FinQA answers judged wrong": results["flag_precision_without_bad_answers"],
    }
    lines = [
        f"| If this share of claims were false | {' | '.join(columns)} |",
        "|---|" + "---|" * len(columns),
    ]
    for share in results["flag_precision"]:
        cells = []
        for column in columns.values():
            row = column[share]
            cells.append(
                "n/a"
                if row["value"] is None
                else f"{row['value']:.0%} ({row['low']:.0%} to {row['high']:.0%})"
            )
        lines.append(f"| {share} | {' | '.join(cells)} |")
    return "\n".join(lines)


def causes_table(results: Mapping[str, Any]) -> str:
    counts = results["false_alarm_causes"]
    rows = [f"| {cause.value} | {counts.get(cause, 0)} |" for cause in Cause]
    if left := counts.get("not_read"):
        rows.append(f"| not read yet | {left} |")
    return "\n".join(["| Cause | False alarms |", "|---|---|", *rows])


# --- checking the labels by hand ----------------------------------------------

SHEET_INTRO = """\
# Claims to check by hand

Decide for each claim whether the report supports it: true, false or unclear.

- Use only the table and the report text below the claim.
- A claim about a percentage may be written as a fraction (0.054) or in percent (5.4).
  Both count as the same number.
- Numbers are rounded to at most five decimal places.
- FinQA writes a missing cell as 2013 or 2014, where the report has a dash.
"""


def pick_for_hand_check(
    claims: Iterable[Claim], labels: Iterable[Label], each: int = 25
) -> list[Claim]:
    """Pick `each` true and `each` false claims in hash order, never two about one question.

    Two answers to the same question would tell the judge that at least one is wrong.
    """
    truths = {label.id: label.truth for label in labels}
    left = {Truth.TRUE: each, Truth.FALSE: each}
    questions: set[str] = set()
    picked = []
    for claim in sorted(claims, key=lambda claim: _order(f"hand-check:{claim.id}")):
        truth = truths[claim.id]
        if left.get(truth, 0) and claim.source not in questions:
            left[truth] -= 1
            questions.add(claim.source)
            picked.append(claim)
    if any(left.values()):
        raise ValueError(f"not enough claims to pick {each} true and {each} false ones")
    return picked


def sheet(claims: Sequence[Claim], examples: Iterable[Example]) -> tuple[str, list[dict[str, Any]]]:
    """Lay the claims out for a judge, as Markdown and as data. Takes no labels on purpose."""
    by_id = {example.id: example for example in examples}
    parts = [SHEET_INTRO]
    items = []
    for number, claim in enumerate(claims, 1):
        example = by_id[claim.source]
        text = [line for line in (*example.pre_text, *example.post_text) if line.strip()]
        width = max((len(row) for row in example.table), default=0)
        rows = [
            f"| {' | '.join(cell.replace('|', '/') for cell in row)} |" + " |" * (width - len(row))
            for row in example.table
        ]
        rows.insert(1, "|" + "---|" * width)
        parts.append(
            f"## {number}. {claim.id}\n\n"
            f"**Question:** {claim.measure}\n\n"
            f"**Claimed answer:** {claim.value}\n\n"
            + "\n".join(rows)
            + "\n\n<details><summary>Report text</summary>\n\n"
            + "\n".join(text)
            + "\n\n</details>\n"
        )
        items.append(
            {
                "number": number,
                "id": claim.id,
                "question": claim.measure,
                "claimed_answer": claim.value,
                "table": example.table,
                "text": text,
            }
        )
    return "\n".join(parts), items


# --- files --------------------------------------------------------------------


def write_jsonl(path: Path, rows: Iterable[Claim | Label]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(asdict(row)) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8", newline="\n")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def read_claims(path: Path) -> list[Claim]:
    return [Claim(**row) for row in _read_jsonl(path)]


def read_labels(path: Path) -> list[Label]:
    return [
        Label(
            row["id"],
            Truth(row["truth"]),
            Mistake(row["mistake"]) if row["mistake"] else None,
            row["correct"],
            row["note"],
        )
        for row in _read_jsonl(path)
    ]


def read_causes(path: Path) -> dict[str, Cause]:
    """The cause given to each false alarm, by claim id. Empty if nobody has read them."""
    if not path.exists():
        return {}
    return {row["id"]: Cause(row["cause"]) for row in _read_jsonl(path)}
