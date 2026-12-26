"""The published numbers must follow from the saved model output."""

import json
from pathlib import Path

import pytest

from veriquant import evaluate
from veriquant.data import TEST, load_examples, load_gold

ROOT = Path(__file__).parent.parent
RESULTS = json.loads((ROOT / "results" / "results.json").read_text(encoding="utf-8"))


def test_readme_table_matches_the_results() -> None:
    assert evaluate.markdown(RESULTS) in (ROOT / "docs/question-answering.md").read_text(
        encoding="utf-8"
    )


@pytest.mark.dataset
@pytest.mark.skipif(not (ROOT / TEST.path).exists(), reason="run `veriquant data` first")
def test_results_can_be_recomputed_from_the_predictions() -> None:
    scored = evaluate.score(
        evaluate.read_predictions(ROOT / "results" / "predictions.jsonl"),
        load_examples(ROOT / TEST.path),
        load_gold(ROOT / TEST.path),
    )
    assert scored == {key: value for key, value in RESULTS.items() if key != "run"}
    assert scored["questions"] == TEST.count
