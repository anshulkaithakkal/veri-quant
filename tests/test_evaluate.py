import json
from pathlib import Path

import pytest

from fakes import FakeClient
from veriquant import evaluate
from veriquant.baseline import to_value
from veriquant.data import load_examples, load_gold
from veriquant.llm import LLM

FIXTURE = Path(__file__).parent / "fixtures" / "mini_finqa.json"


@pytest.mark.parametrize(
    ("reply", "value"),
    [
        ({"kind": "number", "value": 12}, 12.0),
        ({"kind": "percent", "value": 12.5}, 0.125),
        ({"kind": "yes", "value": None}, "yes"),
        ({"kind": "unknown", "value": None}, None),
        ({"kind": "number", "value": None}, None),
        (None, None),
    ],
)
def test_baseline_value(reply: dict | None, value: float | str | None) -> None:
    assert to_value(reply) == value


@pytest.mark.parametrize(
    ("value", "expected", "question", "correct"),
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
def test_is_correct(value, expected, question: str, correct: bool) -> None:
    assert evaluate.is_correct(value, expected, question) is correct


def test_wilson_interval() -> None:
    assert evaluate.wilson(10, 100) == pytest.approx((0.0552, 0.1744), abs=1e-4)
    assert evaluate.wilson(0, 50)[0] == 0.0
    assert evaluate.wilson(0, 0) == (0.0, 1.0)


def test_score_separates_wrong_from_abstained() -> None:
    ids = [example.id for example in load_examples(FIXTURE)]
    right = {"kind": "number", "value": 20}
    predictions = [
        {"id": ids[0], "direct": right, "program": "subtract(120, 100)"},
        # 51 is not in the report: wrong without verification, declined with it
        {"id": ids[1], "direct": right, "program": "add(51, 40)"},
        {"id": ids[2], "direct": {"kind": "yes", "value": None}, "program": "greater(10, 30)"},
        {"id": ids[3], "direct": None, "program": None},
    ]
    results = evaluate.score(predictions, load_examples(FIXTURE), load_gold(FIXTURE))
    counts = {
        system: (metrics["correct"], metrics["wrong"], metrics["abstained"])
        for system, metrics in results["systems"].items()
    }
    assert counts == {"direct": (2, 1, 1), "program": (1, 2, 1), "verified": (1, 1, 2)}
    assert results["systems"]["verified"]["selective_accuracy"]["value"] == 0.5
    assert results["abstentions"]["by_reason"] == {"number_not_found": 1, "no_program": 1}
    assert results["abstentions"]["without_verification"] == {"wrong": 1, "abstained": 1}
    assert "| Program, verified | 25.0%" in evaluate.markdown(results)


def test_predict_keeps_order_and_counts_cost(tmp_path: Path) -> None:
    examples = load_examples(FIXTURE)[:2]
    direct = json.dumps({"kind": "number", "value": 1})
    program = json.dumps({"program": "add(1, 2)"})
    client = FakeClient(direct, program, direct, program)
    llm = LLM(cache_dir=None, client=client)
    predictions = evaluate.predict(llm, examples, workers=1)
    assert [p["id"] for p in predictions] == [e.id for e in examples]
    assert predictions[0]["program"] == "add(1, 2)"
    assert llm.cost == pytest.approx((4000 * 0.10 + 800 * 0.50) / 1e6)

    evaluate.write_predictions(tmp_path / "p.jsonl", predictions)
    assert evaluate.read_predictions(tmp_path / "p.jsonl") == predictions
