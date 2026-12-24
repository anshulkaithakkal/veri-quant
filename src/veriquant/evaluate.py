"""Compare direct answers with programs at three levels of checking."""

import json
import math
from collections import Counter
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veriquant import baseline
from veriquant.data import Example, Gold
from veriquant.dsl import DSLError, Value, execute
from veriquant.generate import generate
from veriquant.llm import LLM
from veriquant.verify import cross_check, same_answer, verify

SYSTEMS = {
    "direct": "Direct answer",
    "program": "Program, not verified",
    "verified": "Program, verified",
    "cross_checked": "Program, verified and cross-checked",
}


@dataclass(frozen=True)
class Tally:
    correct: int
    wrong: int
    abstained: int

    @property
    def total(self) -> int:
        return self.correct + self.wrong + self.abstained

    @property
    def answered(self) -> int:
        return self.correct + self.wrong

    def metrics(self) -> dict[str, Any]:
        def rate(count: int, total: int) -> dict[str, Any]:
            low, high = wilson(count, total)
            return {"value": count / total if total else None, "low": low, "high": high}

        return {
            "correct": self.correct,
            "wrong": self.wrong,
            "abstained": self.abstained,
            "wrong_rate": rate(self.wrong, self.total),
            "accuracy": rate(self.correct, self.total),
            "coverage": rate(self.answered, self.total),
            "selective_accuracy": rate(self.correct, self.answered),
        }


def wilson(count: int, total: int) -> tuple[float, float]:
    """95% Wilson score interval for a proportion."""
    if total == 0:
        return 0.0, 1.0
    z = 1.96
    p = count / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return max(0.0, (centre - margin) / scale), min(1.0, (centre + margin) / scale)


def _run_unverified(program: str | None, example: Example) -> Value | None:
    if program is None:
        return None
    try:
        value = execute(program, example.table)
    except DSLError:
        return None
    return None if isinstance(value, float) and not math.isfinite(value) else value


def predict(llm: LLM, examples: Sequence[Example], workers: int = 8) -> list[dict[str, Any]]:
    """Collect both raw model outputs for every question."""

    def one(example: Example) -> dict[str, Any]:
        return {
            "id": example.id,
            "direct": baseline.answer(llm, example),
            "program": generate(llm, example),
        }

    pool = ThreadPoolExecutor(workers)
    try:
        return list(pool.map(one, examples))
    finally:
        # After an error, do not keep paying for the questions still in the queue.
        pool.shutdown(cancel_futures=True)


def score(
    predictions: Iterable[dict[str, Any]],
    examples: Sequence[Example],
    gold: dict[str, Gold],
) -> dict[str, Any]:
    """Score raw model outputs. Needs no model access, so anyone can repeat it."""
    by_id = {example.id: example for example in examples}
    outcomes: dict[str, Counter[str]] = {system: Counter() for system in SYSTEMS}
    reasons: Counter[str] = Counter()
    rejected: Counter[str] = Counter()

    for prediction in predictions:
        example = by_id[prediction["id"]]
        expected = gold[example.id].exe_ans
        verdict = verify(prediction["program"], example)
        direct = baseline.to_value(prediction["direct"])
        checked = cross_check(verdict, direct, example.question)
        values = {
            "direct": direct,
            "program": _run_unverified(prediction["program"], example),
            "verified": verdict.value,
            "cross_checked": checked.value,
        }
        outcome = {
            system: "abstained"
            if value is None
            else "correct"
            if same_answer(value, expected, example.question)
            else "wrong"
            for system, value in values.items()
        }
        for system, result in outcome.items():
            outcomes[system][result] += 1
        if checked.reason:
            reasons[checked.reason.value] += 1
            rejected[outcome["program"]] += 1

    return {
        "questions": sum(outcomes["direct"].values()),
        "systems": {
            system: Tally(counts["correct"], counts["wrong"], counts["abstained"]).metrics()
            for system, counts in outcomes.items()
        },
        "abstentions": {
            "by_reason": dict(reasons.most_common()),
            "outcome_without_checks": dict(rejected.most_common()),
        },
    }


def markdown(results: dict[str, Any]) -> str:
    def cell(metric: dict[str, Any]) -> str:
        if metric["value"] is None:
            return "n/a"
        return f"{metric['value']:.1%} ({metric['low']:.1%} to {metric['high']:.1%})"

    lines = [
        "| System | Wrong answers | Accuracy | Coverage | Accuracy when answering |",
        "|---|---|---|---|---|",
    ]
    for system, name in SYSTEMS.items():
        metrics = results["systems"][system]
        cells = (
            cell(metrics[key])
            for key in ("wrong_rate", "accuracy", "coverage", "selective_accuracy")
        )
        lines.append(f"| {name} | {' | '.join(cells)} |")
    return "\n".join(lines)


def write_predictions(path: Path, predictions: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(json.dumps(prediction) + "\n" for prediction in predictions)
    path.write_text(lines, encoding="utf-8", newline="\n")


def read_predictions(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
