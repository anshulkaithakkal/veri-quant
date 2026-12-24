import re
from pathlib import Path

import pytest

from veriquant.data import TEST, Example, load_examples, load_gold
from veriquant.verify import Reason, Verdict, cross_check, same_answer, verify

REAL_DATA = Path(__file__).parent.parent / TEST.path

EXAMPLE = Example(
    id="ACME/2019/page_1.pdf-1",
    pre_text=("sales rose 8.75% in 2019 .",),
    post_text=("a further $ 1,250.5 million is due after .5 years .",),
    table=(("", "2019", "2018"), ("sales", "$ 120", "$ 100"), ("loss", "-40 ( 40 )", "n/a")),
    question="what is the change in sales, assuming a tax rate of 21%?",
)


@pytest.mark.parametrize(
    ("program", "value"),
    [
        ("subtract(120, 100), divide(#0, 100)", 0.2),
        ("multiply(120, 8.75%)", 10.5),
        ("divide(1250.5, const_1000)", 1.2505),
        ("multiply(100, 21%)", 21.0),  # only the question mentions 21%
        ("add(-40, 0.5)", -39.5),
        ("table_max(sales, none)", 120.0),
        ("greater(120, 100)", "yes"),
    ],
)
def test_accepts(program: str, value: float | str) -> None:
    verdict = verify(program, EXAMPLE)
    assert verdict.accepted
    assert verdict.value == (value if isinstance(value, str) else pytest.approx(value))


@pytest.mark.parametrize(
    ("program", "reason"),
    [
        (None, Reason.NO_PROGRAM),
        ("", Reason.INVALID_PROGRAM),
        ("the answer is 20", Reason.INVALID_PROGRAM),
        ("add(sales, 100)", Reason.INVALID_PROGRAM),
        ("subtract(121, 100)", Reason.NUMBER_NOT_FOUND),
        ("subtract(12, 100)", Reason.NUMBER_NOT_FOUND),  # part of 120 is not a match
        ("subtract(120, const_5829)", Reason.UNKNOWN_CONSTANT),
        ("table_sum(loss, none)", Reason.EXECUTION_FAILED),
        ("subtract(100, 100), divide(120, #0)", Reason.EXECUTION_FAILED),
    ],
)
def test_abstains(program: str | None, reason: Reason) -> None:
    verdict = verify(program, EXAMPLE)
    assert verdict.reason == reason
    assert verdict.value is None


def test_abstains_on_overflow_to_infinity() -> None:
    steps = ["multiply(const_1000000000, const_1000000000)"]
    steps += [f"multiply(#{i}, #{i})" for i in range(6)]
    assert verify(", ".join(steps), EXAMPLE).reason == Reason.NOT_FINITE


@pytest.mark.parametrize(
    ("value", "expected", "question", "same"),
    [
        (100.9, 100.0, "total?", True),
        (101.1, 100.0, "total?", False),
        (-100.0, 100.0, "total?", False),
        (0.05, 5.0, "what percent?", True),
        (5.0, 0.05, "what % of sales?", True),
        (0.05, 5.0, "total?", False),
        (0.0, 0.0, "total?", True),
        ("yes", "yes", "is it?", True),
        ("no", "yes", "is it?", False),
        (1.0, "yes", "is it?", False),
    ],
)
def test_same_answer(value, expected, question: str, same: bool) -> None:
    assert same_answer(value, expected, question) is same


@pytest.mark.parametrize("direct", [None, 0.3, "yes"])
def test_cross_check_declines_a_different_answer(direct: float | str | None) -> None:
    assert cross_check(Verdict(value=0.2), direct, "ratio?").reason == Reason.DISAGREEMENT


def test_cross_check_keeps_a_matching_answer() -> None:
    assert cross_check(Verdict(value=0.2), 0.2001, "ratio?") == Verdict(value=0.2)


def test_cross_check_keeps_the_original_reason() -> None:
    declined = Verdict(reason=Reason.NO_PROGRAM)
    assert cross_check(declined, 0.2, "ratio?") is declined


needs_real_data = pytest.mark.skipif(not REAL_DATA.exists(), reason="run `veriquant data` first")


@pytest.mark.dataset
@needs_real_data
def test_accepts_every_gold_program() -> None:
    gold = load_gold(REAL_DATA)
    rejected = [
        (example.id, verdict)
        for example in load_examples(REAL_DATA)
        if not (verdict := verify(gold[example.id].program, example)).accepted
    ]
    assert rejected == []


@pytest.mark.dataset
@needs_real_data
def test_rejects_gold_programs_with_an_invented_number() -> None:
    gold = load_gold(REAL_DATA)
    number = re.compile(r"(?<=\()\d[\d.]*(?=,)")
    checked = 0
    for example in load_examples(REAL_DATA):
        program, changed = number.subn("987654.321", gold[example.id].program, count=1)
        if changed:
            checked += 1
            assert verify(program, example).reason == Reason.NUMBER_NOT_FOUND
    assert checked > 1000
