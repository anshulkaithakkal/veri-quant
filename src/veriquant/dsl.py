"""Parse and execute FinQA programs.

A program is a comma-separated list of steps, each `op(arg1, arg2)`:

    subtract(5829, 5735), divide(#0, 5735)

`#k` refers to the result of step k (0-based, earlier steps only). The value of a
program is the result of its last step.

Programs come from a language model, so they are untrusted: nothing here calls
`eval`, and every failure is raised as `DSLError`.
"""

import math
import re
from collections.abc import Callable, Sequence

Step = tuple[str, tuple[str, str]]
Value = float | str  # a str is only ever "yes" or "no" (from `greater`)
Table = Sequence[Sequence[str]]


class DSLError(ValueError):
    """A program that cannot be parsed or executed."""


ARITHMETIC: dict[str, Callable[[float, float], Value]] = {
    "add": lambda a, b: a + b,
    "subtract": lambda a, b: a - b,
    "multiply": lambda a, b: a * b,
    "divide": lambda a, b: a / b,
    "exp": lambda a, b: a**b,
    "greater": lambda a, b: "yes" if a > b else "no",
}
TABLE: dict[str, Callable[[list[float]], float]] = {
    "table_sum": math.fsum,
    "table_average": lambda values: math.fsum(values) / len(values),
    "table_max": max,
    "table_min": min,
}

_STEP = re.compile(r"\s*(\w+)\s*\(([^()]*)\)\s*")
_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)", re.ASCII)
_REF = re.compile(r"#(\d{1,4})", re.ASCII)
_CONST = re.compile(r"const_(m?)(\d+(?:\.\d+)?)", re.ASCII)


def split_steps(program: str) -> list[Step]:
    """Split a program into `(op, (arg1, arg2))` steps, checking syntax only."""
    steps: list[Step] = []
    position = 0
    while True:
        match = _STEP.match(program, position)
        if match is None:
            raise DSLError(f"expected op(arg1, arg2) at {program[position : position + 40]!r}")
        op = match[1]
        if op not in ARITHMETIC and op not in TABLE:
            raise DSLError(f"unknown operation {op!r}")
        args = [arg.strip() for arg in match[2].split(",")]
        if len(args) != 2:
            raise DSLError(f"{op} takes 2 arguments, got {len(args)}")
        steps.append((op, (args[0], args[1])))

        position = match.end()
        if position == len(program):
            return steps
        if program[position] != ",":
            raise DSLError(f"expected a comma at {program[position : position + 40]!r}")
        position += 1


def parse_number(text: str) -> float:
    """Parse a plain decimal, with an optional trailing % that divides by 100.

    `float` alone would also accept "nan", "inf", "1e5" and "1_000".
    """
    digits = text.removesuffix("%")
    if not _NUMBER.fullmatch(digits):
        raise DSLError(f"not a number: {text!r}")
    value = float(digits)
    if not math.isfinite(value):
        raise DSLError(f"number out of range: {text[:20]!r}...")
    return value / 100 if text.endswith("%") else value


def resolve_arg(arg: str, results: Sequence[Value]) -> float:
    """Turn an arithmetic argument (number, `#k` or `const_N`) into a float.

    `const_m1` is FinQA's spelling of -1.
    """
    if ref := _REF.fullmatch(arg):
        index = int(ref[1])
        if index >= len(results):
            raise DSLError(f"{arg} refers to a step that has not run")
        value = results[index]
        if isinstance(value, str):
            raise DSLError(f"{arg} is {value!r}, not a number")
        return value
    if const := _CONST.fullmatch(arg):
        value = parse_number(const[2])
        return -value if const[1] else value
    return parse_number(arg)


def apply_op(op: str, a: float, b: float) -> Value:
    """Apply an arithmetic operation. `greater` returns "yes" or "no"."""
    if op not in ARITHMETIC:
        raise DSLError(f"unknown arithmetic operation {op!r}")
    try:
        result = ARITHMETIC[op](a, b)
    except ArithmeticError as error:
        raise DSLError(f"{op}({a}, {b}): {error}") from error
    if isinstance(result, complex):  # negative base, fractional exponent
        raise DSLError(f"{op}({a}, {b}) is not a real number")
    return result


def parse_cell(cell: str) -> float:
    """Parse a table cell such as "$ 1,234.5", "12.5%" or "$ -7922 ( 7922 )".

    FinQA repeats negative amounts in brackets after the signed number, so
    everything from the first bracket on is dropped.
    """
    return parse_number(re.sub(r"[$,\s]", "", cell.split("(")[0]))


def table_op(op: str, row_name: str, table: Table) -> float:
    """Apply a table operation to the row whose first cell is `row_name`."""
    if op not in TABLE:
        raise DSLError(f"unknown table operation {op!r}")
    rows = [row for row in table if row and row[0].strip() == row_name.strip()]
    if len(rows) != 1:
        raise DSLError(f"{len(rows)} rows are named {row_name!r}, expected 1")
    values = [parse_cell(cell) for cell in rows[0][1:]]
    if not values:
        raise DSLError(f"row {row_name!r} has no values")
    try:
        return TABLE[op](values)
    except OverflowError as error:
        raise DSLError(f"{op}({row_name}): {error}") from error


def execute(program: str, table: Table = ()) -> Value:
    """Run a program and return the result of its last step."""
    results: list[Value] = []
    for op, (first, second) in split_steps(program):
        if op in TABLE:
            if second != "none":
                raise DSLError(f"{op} takes a row name and `none`, got {second!r}")
            results.append(table_op(op, first, table))
        else:
            results.append(apply_op(op, resolve_arg(first, results), resolve_arg(second, results)))
    return results[-1]
