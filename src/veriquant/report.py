"""Print a check for a person, or write it as JSON for a program."""

import re
from collections.abc import Iterable, Sequence
from importlib.metadata import version
from itertools import groupby
from pathlib import Path
from typing import Any

from veriquant.check import MODEL_SAYS, Assumption, Check, CheckResult
from veriquant.claims import Finding
from veriquant.compare import calculation_text
from veriquant.memo import MemoNumber, NotChecked
from veriquant.source import Place
from veriquant.units import CURRENCY, SCALE_NAMES
from veriquant.word import Comment, Document

RULE = (
    "Show the user the summary. Call a number verified only if its status is proven. List every "
    "wrong and can't-prove number with its reason. Numbers in not_checked were not checked. This "
    "covers only this exact text: check again after any edit. If assumptions is not empty, name "
    "each assumed unit and ask the user to confirm it."
)
CAUTION = (
    "Proven means the memo matches the source file. It does not mean the source is right.\n"
    "{} and can pick the wrong one. Compare the cells for any number that matters."
)
_LAST_DIGIT = "LAST DIGIT ({}): wrong, but only in the last digit"
_LOOKS_WRONG = "LOOKS WRONG ({}): the AI found a problem that code could not confirm"
_ONLY_WORDING = (
    "NUMBER MATCHES, WORDING NOT CONFIRMED ({}): the number is in the cell shown. Code could not "
    "confirm that the words fit, so compare them"
)
_HEADINGS = {
    Finding.WRONG: "WRONG ({}): fix these",
    Finding.CANT_PROVE: "CAN'T PROVE ({}): check these by hand",
    Finding.PROVEN: "PROVEN ({})",
}
_MOST_NAMED = 5
_LONGEST_QUOTE = 300
_NOT_CHECKED = {
    NotChecked.FORECAST: ("a forecast", "forecasts"),
    NotChecked.IN_WORDS: ("an amount in words", "amounts in words"),
    NotChecked.DATE: ("a date, time or period", "dates, times or periods"),
    NotChecked.PERIOD: (
        "a length of time that names a period",
        "lengths of time that name a period",
    ),
    NotChecked.RANK: ("a rank or position", "ranks or positions"),
    NotChecked.NUMBERING: ("a heading or list number", "heading or list numbers"),
    NotChecked.REFERENCE: ("a reference or name", "references or names"),
    NotChecked.LINK: ("a link, address or file name", "links, addresses or file names"),
    NotChecked.CONSTANT: ("a constant in a formula", "constants in formulas"),
    NotChecked.UNIT: ("a unit", "units"),
}
# Numbers that claim nothing. A forecast or "one billion dollars" may be wrong all the same.
_NO_CLAIM = (
    NotChecked.DATE,
    NotChecked.PERIOD,
    NotChecked.NUMBERING,
    NotChecked.REFERENCE,
    NotChecked.LINK,
    NotChecked.CONSTANT,
    NotChecked.UNIT,
)
_ONE_BY_ONE = (NotChecked.FORECAST, NotChecked.IN_WORDS)


def exit_code(check: Check) -> int:
    """0 if every number is proven, 4 if any is wrong, 3 if any is unproven or none was found."""
    if check.with_status(Finding.WRONG):
        return 4
    return 0 if all_proven(check) else 3


def all_proven(check: Check) -> bool:
    proven = len(check.with_status(Finding.PROVEN)) == len(check.results)
    open_ones = any(_why_skipped(number) not in _NO_CLAIM for number in check.not_checked)
    guessed = any(result.guesses_unit for result in check.results)
    unread = check.memo.hidden or check.document.unread
    clean = not (check.assumptions or unread or open_ones or guessed)
    return bool(check.results) and proven and clean


def summary(check: Check) -> str:
    """What needs a reader comes first: "0 wrong" at the start would read as "all is well"."""
    skipped = len(check.not_checked)
    end = f"{skipped} number{'' if skipped == 1 else 's'} not checked."
    total = len(check.results)
    if not total:
        return f"No numbers to check. {end}"
    left = [result for result in check.results if result.status is not Finding.PROVEN]
    assumed = sum(assumption.figures for assumption in check.assumptions)
    proven = f"{total - len(left)} proven{f' ({assumed} with an assumed unit)' if assumed else ''}."
    if not left:
        return f"All numbers checked are proven: {proven} {end}"
    minor = sum(result.minor for result in left)
    counts = [
        (
            check.with_status(Finding.WRONG),
            f"wrong ({minor} only in the last digit)" if minor else "wrong",
        ),
        (
            _looking_wrong(left),
            f"look{'s' * (len(_looking_wrong(left)) == 1)} wrong{_suspects(check)}",
        ),
        ([r for r in left if r.only_wording], "right in value but not confirmed in wording"),
        ([r for r in left if _is_plainly_open(r)], "can't be proven"),
    ]
    kinds = ", ".join(f"{len(results)} {what}" for results, what in counts if results)
    needs = "needs" if len(left) == 1 else "need"
    return f"{len(left)} of {total} numbers {needs} your eyes: {kinds}. {proven} {end}"


def _looking_wrong(results: Iterable[CheckResult]) -> list[CheckResult]:
    return [result for result in results if result.suspected]


def _is_plainly_open(result: CheckResult) -> bool:
    unproven = result.status is Finding.CANT_PROVE
    return unproven and not result.suspected and not result.only_wording


def _suspects(check: Check) -> str:
    """The unproven numbers that look wrong, by name: they are the first thing to look at."""
    found = [result.number for result in check.results if result.suspected]
    named = [
        f"{_clean(number.text)} {_on(number.line, check.document)}"
        for number in found[:_MOST_NAMED]
    ]
    if len(found) > _MOST_NAMED:
        named.append(f"{len(found) - _MOST_NAMED} more")
    return f" ({_and(named)})" if found else ""


def _at(line: int, document: Document) -> str:
    return document.places.get(line, f"Line {line}")


def _on(line: int, document: Document) -> str:
    place = document.places.get(line, "")
    return f"in {place[0].lower()}{place[1:]}" if place else f"on line {line}"


def word_summary(check: Check) -> str:
    """The first comment in a Word file."""
    lines = [
        f"Checked with VeriQuant. {summary(check)}",
        *(_assumption(assumption) for assumption in check.assumptions),
        *(f"Note: {notice}." for notice in check.notices),
        "Every number without a comment was proven or is listed as not checked in report.txt. "
        "Proven means that the report matches the source file, not that the source is right.",
    ]
    return "\n".join(map(_clean, lines))


def word_comments(check: Check) -> list[Comment]:
    """A comment for every number that is not proven, on the number itself."""
    found = []
    for result in sorted(check.results, key=lambda result: result.number.start):
        if result.status is Finding.PROVEN:
            continue
        title = _heading(result).partition(" (")[0]
        lines = [title, *(f"{label} {value}".strip() for label, value in _parts(result))]
        text = "\n".join(map(_clean, lines))
        found.append(Comment(result.number.start, result.number.end, text))
    return found


def _clean(text: str) -> str:
    """Files and replies may hold characters that move the cursor or change the screen."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]+", " ", text)


# --- for a person -------------------------------------------------------------


def text(check: Check, memo_name: str, cost: str, by_model: bool = True) -> str:
    """The report. `by_model` is False for a sample that no model has answered."""
    files = _and(list(dict.fromkeys(Path(file.path).name for file in check.library.files)))
    lines = [_clean(f"{memo_name} checked against {files}"), summary(check)]
    lines += [_clean(_assumption(assumption)) for assumption in check.assumptions]
    lines += [_clean(line) for line in _again(check)]
    below = _workings(check.results)
    inside = {id(result) for results in below.values() for result in results}
    count = 0
    # The results are sorted, so each heading comes up once.
    for heading, results in groupby(check.results, _heading):
        group = list(results)
        under = sum(id(result) in inside for result in group)
        where = f", {under} of them inside the calculation of another number" if under else ""
        lines += ["", heading.format(f"{len(group)}{where}")]
        for result in group:
            count += 1  # the id in the JSON, so it also counts what is shown elsewhere
            if id(result) not in inside:
                where = _at(result.number.line, check.document)
                lines += ["", *_entry(count, result, where)]
                workings = dict.fromkeys(_working(part) for part in below.get(id(result), []))
                lines += [f"   {_clean(line)}" for line in workings]
    if check.not_checked:
        lines += ["", f"NOT CHECKED ({len(check.not_checked)})"]
        lines += [f"   {_clean(line)}" for line in _skipped(check)]
    who = (
        "An AI model picked these cells" if by_model else "In a real check an AI model picks cells"
    )
    caution = [CAUTION.format(who)] if check.results else []
    lines += ["", *caution, f"{summary(check)} {cost}"]
    return "\n".join(lines) + "\n"


def _again(check: Check) -> list[str]:
    """After an edit: what is new, so that a reader need not look at the rest again."""
    if not check.after:
        return []
    asked = [result for result in check.results if result.number.id not in check.kept]
    many = "1 number was" if len(asked) == 1 else f"{len(asked)} numbers were"
    same = len(check.results) - len(asked)
    lines = [
        "",
        f"SINCE {check.after}: {many} asked again, because an edit may have changed what they "
        f"mean or rest on. For the other {same}, the words and the cells are the same, and code "
        "compared them again.",
    ]
    for result in sorted(asked, key=lambda result: result.number.id):
        where = _at(result.number.line, check.document)
        lines.append(f"   {where}: {result.number.text} {_state(result)}")
    return lines


def _state(result: CheckResult) -> str:
    if result.status is Finding.PROVEN:
        return "is proven"
    if result.status is Finding.WRONG:
        return "is wrong"
    if result.only_wording:
        return "matches a number, but its wording is not confirmed"
    return "looks wrong" if result.suspected else "can't be proven"


def _workings(results: Sequence[CheckResult]) -> dict[int, list[CheckResult]]:
    """The proven figures of a "how derived" column, by the result of the row they belong to.

    Only proven ones. A figure that needs attention keeps its own entry.
    """
    owners: dict[int, CheckResult] = {}
    for result in results:
        if not result.number.in_working:
            owner = owners.setdefault(result.number.line, result)
            if result.number.start < owner.number.start:
                owners[result.number.line] = result
    below: dict[int, list[CheckResult]] = {}
    for result in results:
        proven = result.status is Finding.PROVEN and not result.assumes_unit
        if result.number.in_working and proven and result.number.line in owners:
            below.setdefault(id(owners[result.number.line]), []).append(result)
    return below


def _working(result: CheckResult) -> str:
    figures = ", ".join(_figure(place, with_unit=True) for place in result.places)
    return f"Its calculation uses {result.number.text}, proven by {figures}"


def _heading(result: CheckResult) -> str:
    if result.minor:
        return _LAST_DIGIT
    if result.only_wording:
        return _ONLY_WORDING
    return _LOOKS_WRONG if result.suspected else _HEADINGS[result.status]


def _assumption(assumption: Assumption) -> str:
    many = "1 figure assumes" if assumption.figures == 1 else f"{assumption.figures} figures assume"
    return (
        f"{Path(assumption.path).name} states no unit. {many} {assumption.unit}. "
        f"Confirm with --units {SCALE_NAMES[assumption.scale]}."
    )


def _entry(count: int, result: CheckResult, where: str) -> list[str]:
    number = result.number
    parts = _parts(result)
    width = 14 if any(label not in ("Why:", "Next:") for label, _ in parts) else 6
    lines = [f'{count}. {where}: "{_clean(number.claim)}"']
    for label, value in parts:
        lines.append(f"   {label:<{width}}{_clean(value)}")
    return lines


def _parts(result: CheckResult) -> list[tuple[str, str]]:
    says = result.answer.reasoning if result.answer and result.suspected else ""
    wrong_value = result.status is Finding.WRONG and result.value == "differs"
    parts: list[tuple[str, str]] = []
    if says and MODEL_SAYS not in result.reason:
        parts.append(("AI says:", says))
    if wrong_value:
        parts.append(("Source gives:", result.source_value or ""))
    elif result.reason:
        parts.append(("Why:", result.reason))
    if result.next_step:
        parts.append(("Next:", result.next_step))
    parts += _cells(result)
    if result.result and (steps := calculation_text(result.number, result.result)):
        parts.append(("Calculation:", steps))
    if wrong_value and result.cause:
        parts.append(("Likely cause:", result.cause))
    elif wrong_value and result.code != "mismatch":
        parts.append(("Why:", result.reason))
    if result.note and result.note not in result.reason:
        parts.append(("Note:", result.note))
    return parts


def _cells(result: CheckResult) -> list[tuple[str, str]]:
    places = result.places
    shown = [_figure(place, with_unit=len(places) == 1) for place in places]
    if not shown:
        return []
    in_text = any(place.quote for place in places)
    if in_text:
        label = "Figure:" if len(shown) == 1 else "Figures:"
    else:
        label = "Cell:" if len(shown) == 1 else "Cells:"
    parts = [(label, shown[0]), *(("", line) for line in shown[1:])]
    # The source's own words, so that a reader can see at a glance if they do not fit the memo.
    titles = dict.fromkeys(p.title for p in places if _names(p.title))
    quotes = dict.fromkeys(_shortened(p.quote, p.cell.raw) for p in places if p.quote)
    parts += [("Table title:", f'"{title}"') for title in titles]
    parts += [("Source says:", f'"{quote}"') for quote in quotes]
    notes = dict.fromkeys(p.note for p in places if p.note)
    parts += [("Footnote:", f'"{note}"') for note in notes]
    return parts


def _shortened(quote: str, figure: str) -> str:
    """The part of a long passage around its figure."""
    if len(quote) <= _LONGEST_QUOTE:
        return quote
    start = max(0, quote.find(figure) - _LONGEST_QUOTE // 2)
    part = quote[start : start + _LONGEST_QUOTE]
    return f"{'... ' if start else ''}{part}{' ...' if quote[start:] != part else ''}"


def _names(title: str) -> bool:
    """Whether a table title says more than its unit: "Average balances (USD in millions)"."""
    unit = r"in|of|dollars|amounts|ones|thousands|millions|billions|trillions|US"
    return re.search(r"[^\W\d_]", re.sub(rf"{CURRENCY}|\b(?:{unit})\b", "", title)) is not None


def _figure(place: Place, with_unit: bool) -> str:
    raw = " ".join(place.cell.raw.split())
    if place.prose:
        return f"{place.source} line {place.line} = {raw}"
    heading = f" > {place.full_heading}" if place.heading or not place.quote else ""
    line = f" line {place.line}" if place.quote else ""
    # A long title gets its own line, so only its unit goes here.
    stated = place.unit.text
    if _names(stated.removesuffix(", from --units")):
        stated = f"in {SCALE_NAMES[place.unit.scale]}" if place.unit.scale else ""
        stated += ", assumed" if place.unit.text.endswith(", assumed") else ""
    unit = f" ({stated})" if with_unit and stated else ""
    cell = f" [{place.cell_name}]" if place.cell_name else ""
    return f"{place.source}{line} > {place.full_name}{heading} = {raw}{unit}{cell}"


def _skipped(check: Check) -> Iterable[str]:
    groups: dict[NotChecked, list[MemoNumber]] = {reason: [] for reason in _NOT_CHECKED}
    for number in check.not_checked:
        groups[_why_skipped(number)].append(number)
    for reason, numbers in groups.items():
        one, several = _NOT_CHECKED[reason]
        if reason in _ONE_BY_ONE:
            for number in numbers:
                yield f'{_at(number.line, check.document)}: "{number.text}" is {one}.'
        elif len(numbers) == 1:
            where = _at(numbers[0].line, check.document)
            yield f"{where}: {numbers[0].text} is {one}."
        elif numbers and check.document.places:
            where = "; ".join(dict.fromkeys(_at(n.line, check.document) for n in numbers))
            yield f"{where}: {_and([n.text for n in numbers])} are {several}."
        elif numbers:
            lines = ", ".join(str(line) for line in dict.fromkeys(n.line for n in numbers))
            many = "s" if "," in lines else ""
            yield f"Line{many} {lines}: {_and([n.text for n in numbers])} are {several}."


def _why_skipped(number: MemoNumber) -> NotChecked:
    return number.skip or NotChecked.FORECAST


def _and(names: Sequence[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


# --- for a program ------------------------------------------------------------


def as_json(
    check: Check, memo_path: str | None, memo_sha256: str, model: str, cost: float
) -> dict[str, Any]:
    counts = {status.value: len(check.with_status(status)) for status in Finding}
    return {
        "schema_version": 1,
        "veriquant_version": version("veriquant"),
        "model": model,
        "all_proven": all_proven(check),
        "summary": summary(check),
        "rule": RULE,
        "counts": {
            "found": len(check.memo.numbers),
            "wrong": counts["wrong"],
            "cant_prove": counts["cant_prove"],
            "proven": counts["proven"],
            "not_checked": len(check.not_checked),
            # Parts of the counts above, not further numbers.
            "cant_prove_suspected": sum(result.suspected for result in check.results),
            "cant_prove_only_wording": sum(result.only_wording for result in check.results),
            "wrong_minor": sum(result.minor for result in check.results),
        },
        "assumptions": [
            {
                "source": assumption.source,
                "path": assumption.path,
                "unit": assumption.unit,
                "figures": assumption.figures,
            }
            for assumption in check.assumptions
        ],
        "memo": {"path": memo_path, "sha256": memo_sha256},
        "sources": [
            {
                "name": source.name,
                "path": source.path,
                "sha256": source.sha256,
                "units": source.scale_name,
            }
            for source in check.library.sources
        ],
        "results": [
            _result(count, result, check) | {"place": _at(result.number.line, check.document)}
            for count, result in enumerate(check.results, 1)
        ],
        "not_read": list(check.document.unread),
        "not_checked": [
            {
                "line": number.line,
                "number": number.text,
                "reason_code": _why_skipped(number).value,
                "reason": _NOT_CHECKED[_why_skipped(number)][0],
            }
            for number in check.not_checked
        ],
        "cost_usd": round(cost, 6),
    }


def _result(count: int, result: CheckResult, check: Check) -> dict[str, Any]:
    number, answer = result.number, result.answer
    return {
        "id": count,
        "status": result.status.value,
        "line": number.line,
        "number": number.text,
        "claim": number.claim,
        "in_working": number.in_working,
        "source_value": result.source_value,
        "cells": [
            {
                "source": place.source,
                "table_title": place.title,
                "section": place.section,
                "row": place.name,
                "column": place.heading,
                "raw": place.cell.raw,
                "file_line": place.line,
                "cell": place.cell_name or None,
                "quote": place.quote or None,
            }
            for place in result.places
        ],
        "calculation": calculation_text(number, result.result) if result.result else None,
        "reason_code": result.code,
        "reason": result.reason or None,
        "suspected": result.suspected,
        "only_wording": result.only_wording,
        "minor": result.minor,
        "assumes_unit": result.assumes_unit or None,
        "note": result.note or None,
        "kept_from_earlier_check": number.id in check.kept,
        # The two halves of "proven": is it the right number, and is it described rightly?
        "value_check": result.value,
        "description_check": result.description,
        "model_verdict": answer.verdict if answer else None,
        "model_reason": answer.reasoning if answer else None,
    }
