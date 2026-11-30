"""Parse and execute FinQA DSL programs deterministically.

A program is a comma-separated list of steps, each `op(arg1, arg2)`, e.g.

    subtract(5829, 5735), divide(#0, 5735)

`#k` refers to the result of step k (0-based, earlier steps only). The value of a
program is the result of its last step.

Program text comes from an LLM, so it is untrusted: never `eval()` it. Every
failure on bad input is raised as `DSLError`, so callers catch exactly one type.

Plan: plans/step-02-dsl.md
"""

from collections.abc import Sequence

OPS: frozenset[str] = frozenset(
    {"add", "subtract", "multiply", "divide", "exp", "greater"}
)
TABLE_OPS: frozenset[str] = frozenset(
    {"table_sum", "table_average", "table_max", "table_min"}
)

Step = tuple[str, tuple[str, str]]  # (op, (arg1, arg2)), args stripped of whitespace
Value = float | str  # a str is only ever "yes" or "no" (from `greater`)


class DSLError(ValueError):
    """A program that cannot be parsed or executed. The only error this module raises."""


def split_steps(program: str) -> list[Step]:
    """Split a program into steps.

    The whole string must be consumed as `op(a, b)` steps joined by commas;
    surrounding whitespace is allowed. Only syntax is checked here: whether an
    argument is a valid number / ref / row name is decided later.

    >>> split_steps("subtract(5829, 5735), divide(#0, 5735)")
    [('subtract', ('5829', '5735')), ('divide', ('#0', '5735'))]

    Raises:
        DSLError: empty program, op not in OPS | TABLE_OPS, not exactly two
            arguments, missing parenthesis, or leftover text (e.g. a trailing comma).
    """
    raise NotImplementedError


def resolve_arg(arg: str, results: Sequence[Value]) -> float:
    """Turn one arithmetic argument into a float.

    Accepted forms:
        "123", "-4.5"     plain numbers
        "8.75%"           percent, divided by 100 -> 0.0875
        "#k"              results[k]; k must be < len(results) and that result
                          must be a number, not "yes"/"no"
        "const_N"         N            (e.g. const_100 -> 100.0)
        "const_mN"        -N           (const_m1 -> -1.0)

    `float()` alone is not enough: it also accepts "nan", "inf" and "1e400",
    so the parsed value must be finite.

    Raises:
        DSLError: anything else, e.g. a row name, "none", "1,234", "abc", "nan",
            "inf", a ref to a step that hasn't run, or a ref to a yes/no result.
    """
    raise NotImplementedError


def apply_op(op: str, a: float, b: float) -> Value:
    """Apply one arithmetic op (an element of OPS).

    add a+b, subtract a-b, multiply a*b, divide a/b, exp a**b,
    greater -> "yes" if a > b else "no" (equal is "no").

    Raises:
        DSLError: unknown op, division by zero, or `exp` that overflows or
            would give a complex number (negative base, fractional exponent).
    """
    raise NotImplementedError


def parse_cell(cell: str) -> float:
    """Parse one FinQA table cell into a float.

    Drop "$", ",", whitespace, and everything from the first "(" on (FinQA
    writes the absolute value in brackets after the signed number). A trailing
    "%" divides by 100.

        "$ -7922 ( 7922 )" -> -7922.0
        "-1349 ( 1349 )"   -> -1349.0
        "$ 1,234.5"        -> 1234.5
        "12.5%"            -> 0.125

    Raises:
        DSLError: nothing numeric left (e.g. "", "n/a", "( 1349 )"), or the
            result is not finite.
    """
    raise NotImplementedError


def table_op(op: str, row_name: str, table: Sequence[Sequence[str]]) -> float:
    """Apply a table op (an element of TABLE_OPS) to one row of the table.

    The row is the one whose first cell equals `row_name` (both stripped).
    Its values are the remaining cells, parsed with `parse_cell`.
    table_sum / table_average / table_max / table_min over those values.

    Raises:
        DSLError: unknown op, no matching row, more than one matching row
            (ambiguous, so we refuse to guess), no value cells, or a bad cell.
    """
    raise NotImplementedError


def execute(program: str, table: Sequence[Sequence[str]] = ()) -> Value:
    """Run a program and return the last step's result.

    Steps run in order and each result is stored, so `#k` can refer to it.
    Arithmetic ops resolve both args with `resolve_arg`; table ops take a row
    name as arg1 and require arg2 to be exactly "none".

    Any unexpected failure (e.g. OverflowError) is wrapped in DSLError.
    Not checked here (that's verify.py): whether the numbers appear in the
    report, and whether the final result is finite.

    Raises:
        DSLError: on any problem with the program.
    """
    raise NotImplementedError
