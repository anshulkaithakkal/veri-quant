import math
from pathlib import Path

import pytest

from veriquant.data import DATA_PATH, load_examples, load_gold
from veriquant.dsl import (
    DSLError,
    apply_op,
    execute,
    parse_cell,
    resolve_arg,
    split_steps,
    table_op,
)

pytestmark = pytest.mark.xfail(
    raises=NotImplementedError, strict=True, reason="executor not implemented yet"
)

REAL_DATA = Path(__file__).parent.parent / DATA_PATH

TABLE = (
    ("", "2019", "2018", "2017"),
    ("net sales", "$ 100", "$ 200", "$ 300"),
    ("net income", "$ -7922 ( 7922 )", "-1349 ( 1349 )", "1,000"),
    ("other", "n/a", "5", "6"),
    ("dup", "1", "2", "3"),
    ("dup", "4", "5", "6"),
)

# The CAGR program from the real test set: (1 + 1.0814 - 1) ** (1/5) - 1.
CAGR = (
    "subtract(208.14, 100), divide(#0, 100), divide(const_1, const_5), "
    "exp(#1, #2), subtract(#3, const_1)"
)


def close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


# --- split_steps ---------------------------------------------------------------


def test_split_single_step() -> None:
    assert split_steps("subtract(120, 100)") == [("subtract", ("120", "100"))]


def test_split_multi_step_with_refs() -> None:
    assert split_steps("subtract(5829, 5735), divide(#0, 5735)") == [
        ("subtract", ("5829", "5735")),
        ("divide", ("#0", "5735")),
    ]


def test_split_tolerates_whitespace() -> None:
    assert split_steps("  add( 1 ,2 ) ,multiply(#0,  const_100)  ") == [
        ("add", ("1", "2")),
        ("multiply", ("#0", "const_100")),
    ]


def test_split_row_name_with_spaces() -> None:
    assert split_steps("table_average(net change for the year, none)") == [
        ("table_average", ("net change for the year", "none"))
    ]


@pytest.mark.parametrize(
    "program",
    [
        "",
        "   ",
        "foo(1, 2)",
        "add(1)",
        "add(1, 2, 3)",
        "add(1, 2",
        "add 1, 2)",
        "add(1, 2) junk",
        "add(1, 2),",
        "add(1, 2) divide(#0, 3)",
        "add(add(1, 2), 3)",
    ],
)
def test_split_rejects_malformed(program: str) -> None:
    with pytest.raises(DSLError):
        split_steps(program)


# --- resolve_arg ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("arg", "expected"),
    [
        ("123", 123.0),
        ("-4.5", -4.5),
        ("0.05", 0.05),
        ("const_100", 100.0),
        ("const_1000000", 1_000_000.0),
        ("const_m1", -1.0),
        ("#0", 10.0),
        ("#1", 2.5),
    ],
)
def test_resolve_arg_valid(arg: str, expected: float) -> None:
    assert close(resolve_arg(arg, [10.0, 2.5]), expected)


@pytest.mark.parametrize(("arg", "expected"), [("8.75%", 0.0875), ("100%", 1.0), ("-5%", -0.05)])
def test_resolve_arg_percent(arg: str, expected: float) -> None:
    assert close(resolve_arg(arg, []), expected)


@pytest.mark.parametrize(
    "arg",
    [
        "#2",  # only 2 earlier results
        "#-1",
        "#",
        "none",
        "net sales",
        "1,234",
        "abc",
        "",
        "nan",
        "inf",
        "-inf",
        "1e400",
        "const_",
        "const_abc",
        "%",
    ],
)
def test_resolve_arg_rejects(arg: str) -> None:
    with pytest.raises(DSLError):
        resolve_arg(arg, [10.0, 2.5])


def test_resolve_arg_rejects_ref_to_yes_no() -> None:
    with pytest.raises(DSLError):
        resolve_arg("#0", ["yes"])


# --- apply_op ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "a", "b", "expected"),
    [
        ("add", 2.0, 3.0, 5.0),
        ("subtract", 2.0, 3.0, -1.0),
        ("multiply", 2.0, 3.0, 6.0),
        ("divide", 3.0, 2.0, 1.5),
        ("exp", 2.0, 10.0, 1024.0),
    ],
)
def test_apply_arithmetic(op: str, a: float, b: float, expected: float) -> None:
    assert close(apply_op(op, a, b), expected)


def test_exp_is_power() -> None:
    result = apply_op("exp", 1.0814, 0.2)
    assert isinstance(result, float)
    assert math.isclose(result, 1.01577, abs_tol=1e-5)


@pytest.mark.parametrize(
    ("a", "b", "expected"), [(2.0, 1.0, "yes"), (1.0, 2.0, "no"), (1.0, 1.0, "no")]
)
def test_greater(a: float, b: float, expected: str) -> None:
    assert apply_op("greater", a, b) == expected


@pytest.mark.parametrize(
    ("op", "a", "b"),
    [
        ("divide", 1.0, 0.0),
        ("exp", -8.0, 0.5),  # complex result
        ("exp", 10.0, 1000.0),  # overflow
        ("modulo", 1.0, 2.0),
        ("table_sum", 1.0, 2.0),  # table ops don't go through apply_op
    ],
)
def test_apply_op_rejects(op: str, a: float, b: float) -> None:
    with pytest.raises(DSLError):
        apply_op(op, a, b)


# --- parse_cell ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("$ -7922 ( 7922 )", -7922.0),
        ("-1349 ( 1349 )", -1349.0),
        ("$ 829", 829.0),
        ("$ 1,234.5", 1234.5),
        ("895.2", 895.2),
        ("12.5%", 0.125),
        ("  42  ", 42.0),
    ],
)
def test_parse_cell(cell: str, expected: float) -> None:
    assert close(parse_cell(cell), expected)


@pytest.mark.parametrize("cell", ["", "$", "n/a", "( 1349 )", "total", "inf", "nan"])
def test_parse_cell_rejects(cell: str) -> None:
    with pytest.raises(DSLError):
        parse_cell(cell)


# --- table_op ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "expected"),
    [
        ("table_sum", 600.0),
        ("table_average", 200.0),
        ("table_max", 300.0),
        ("table_min", 100.0),
    ],
)
def test_table_ops(op: str, expected: float) -> None:
    assert close(table_op(op, "net sales", TABLE), expected)


def test_table_op_uses_parse_cell() -> None:
    assert close(table_op("table_sum", "net income", TABLE), -7922 - 1349 + 1000)


def test_table_op_strips_row_name() -> None:
    assert close(table_op("table_max", " net sales ", TABLE), 300.0)


@pytest.mark.parametrize(
    ("op", "row"),
    [
        ("table_sum", "missing row"),
        ("table_sum", "dup"),  # two rows match: ambiguous
        ("table_sum", "other"),  # contains "n/a"
        ("table_median", "net sales"),
    ],
)
def test_table_op_rejects(op: str, row: str) -> None:
    with pytest.raises(DSLError):
        table_op(op, row, TABLE)


def test_table_op_rejects_row_without_values() -> None:
    with pytest.raises(DSLError):
        table_op("table_sum", "empty", (("empty",),))


# --- execute -------------------------------------------------------------------


def test_execute_percent_change() -> None:
    result = execute("subtract(5829, 5735), divide(#0, 5735)")
    assert close(result, (5829 - 5735) / 5735)


def test_execute_constants() -> None:
    assert close(execute("divide(574438, const_1000), multiply(#0, const_m1)"), -574.438)


def test_execute_cagr() -> None:
    assert math.isclose(execute(CAGR), 0.01577, abs_tol=1e-5)


def test_execute_table_program() -> None:
    assert close(execute("table_average(net sales, none), divide(#0, 2)", TABLE), 100.0)


def test_execute_greater_returns_yes_no() -> None:
    assert execute("divide(574438, const_1000), greater(655.0, #0)") == "yes"


@pytest.mark.parametrize(
    ("program", "table"),
    [
        ("table_sum(net sales, 2019)", TABLE),  # arg2 must be "none"
        ("table_sum(net sales, none)", ()),  # no table
        ("add(#0, 1)", ()),  # forward reference
        ("add(1, 2), add(#1, 1)", ()),  # ref to itself
        ("greater(2, 1), add(#0, 1)", ()),  # arithmetic on "yes"
        ("add(net sales, 1)", TABLE),  # row name in an arithmetic op
        ("divide(1, 0)", ()),
        ("subtract(1, 1), divide(5, #0)", ()),
        ("exp(10, 1000)", ()),
        ("", ()),
    ],
)
def test_execute_rejects(program: str, table) -> None:
    with pytest.raises(DSLError) as error:
        execute(program, table)
    assert isinstance(error.value, ValueError)


# --- gold sanity check (real data) --------------------------------------------


@pytest.mark.dataset
@pytest.mark.skipif(not REAL_DATA.exists(), reason="run `veriquant data` first")
def test_gold_programs_reproduce_exe_ans() -> None:
    """Our executor must reproduce FinQA's own answers from the gold programs.

    Tight on purpose: exe_ans is rounded to 5 decimals, so that is the only
    difference allowed. The loose 1e-2 eval tolerance would hide executor bugs.
    """
    gold = load_gold(REAL_DATA)
    examples = load_examples(REAL_DATA)
    mismatches: list[str] = []

    for example in examples:
        expected = gold[example.id].exe_ans
        program = gold[example.id].program
        try:
            got: float | str = execute(program, example.table)
        except DSLError as error:
            mismatches.append(f"{example.id} | {program} | error: {error} | expected {expected!r}")
            continue
        if isinstance(expected, str) or isinstance(got, str):
            ok = got == expected
        else:
            ok = math.isclose(got, expected, rel_tol=0, abs_tol=1e-5)
        if not ok:
            mismatches.append(f"{example.id} | {program} | got {got!r} | expected {expected!r}")

    total = len(examples)
    matched = total - len(mismatches)
    rate = matched / total
    print(f"\nmatched {matched}/{total} ({rate:.2%})")
    for line in mismatches[:10]:
        print("  " + line)

    # Starting floor. Raise it to the observed rate after the first real run.
    assert rate >= 0.95
