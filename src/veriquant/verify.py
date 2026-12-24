"""Decide whether a generated program can be trusted.

A program is accepted only if it parses, uses numbers that are actually in the
report or the question, runs, and gives a finite result. This cannot tell whether
the model picked the right number, only that it did not make one up.
"""

import math
import re
from dataclasses import dataclass
from enum import StrEnum

from veriquant.data import Example
from veriquant.dsl import ARITHMETIC, DSLError, Value, execute, parse_number, split_steps

# Unit conversions and small counts. Any other constant is rejected: otherwise the
# model could write an invented figure as `const_5829` and skip the number check.
CONSTANTS = frozenset(
    {f"const_{n}" for n in range(1, 11)} | {f"const_{10**n}" for n in range(2, 10)} | {"const_m1"}
)

_NUMBER_IN_TEXT = re.compile(r"\d[\d,]*(?:\.\d+)?|\.\d+", re.ASCII)


class Reason(StrEnum):
    NO_PROGRAM = "no_program"
    INVALID_PROGRAM = "invalid_program"
    UNKNOWN_CONSTANT = "unknown_constant"
    NUMBER_NOT_FOUND = "number_not_found"
    EXECUTION_FAILED = "execution_failed"
    NOT_FINITE = "not_finite"


@dataclass(frozen=True)
class Verdict:
    """Either a value, or the reason for abstaining."""

    value: Value | None = None
    reason: Reason | None = None
    detail: str = ""

    @property
    def accepted(self) -> bool:
        return self.reason is None


def numbers_in(text: str) -> set[float]:
    return {float(match.replace(",", "")) for match in _NUMBER_IN_TEXT.findall(text)}


def known_numbers(example: Example) -> set[float]:
    """Every number in the report or the question, without its sign.

    Signs are dropped because reports write negatives in several ways. Questions
    count as a source because some state a figure the report does not.
    """
    cells = (cell for row in example.table for cell in row)
    text = "\n".join((*example.pre_text, *cells, *example.post_text, example.question))
    return numbers_in(text)


def verify(program: str | None, example: Example) -> Verdict:
    if program is None:
        return Verdict(reason=Reason.NO_PROGRAM)
    try:
        steps = split_steps(program)
    except DSLError as error:
        return Verdict(reason=Reason.INVALID_PROGRAM, detail=str(error))

    known = known_numbers(example)
    for arg in (arg for op, args in steps if op in ARITHMETIC for arg in args):
        if arg.startswith("#"):
            continue
        if arg.startswith("const_"):
            if arg not in CONSTANTS:
                return Verdict(reason=Reason.UNKNOWN_CONSTANT, detail=arg)
            continue
        try:
            # "8.75%" has to match the "8.75" printed in the report, not 0.0875.
            number = abs(parse_number(arg.removesuffix("%")))
        except DSLError as error:
            return Verdict(reason=Reason.INVALID_PROGRAM, detail=str(error))
        if number not in known:
            return Verdict(reason=Reason.NUMBER_NOT_FOUND, detail=arg)

    try:
        value = execute(program, example.table)
    except DSLError as error:
        return Verdict(reason=Reason.EXECUTION_FAILED, detail=str(error))
    if isinstance(value, float) and not math.isfinite(value):
        return Verdict(reason=Reason.NOT_FINITE, detail=str(value))
    return Verdict(value=value)
