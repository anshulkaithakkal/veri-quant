from pathlib import Path

import psycopg
import pytest

from veriquant.data import load_pages
from veriquant.store import Store
from veriquant.verify import Reason, Verdict

PAGES = load_pages(Path(__file__).parent / "fixtures" / "mini_finqa.json")
PAGE = PAGES["AAA/2019/page_1.pdf"]


def test_pages_survive_a_round_trip(store: Store) -> None:
    store.add_pages(PAGES.values())
    assert {page_id: store.page(page_id) for page_id in PAGES} == PAGES
    assert store.page("missing") is None


def test_loading_twice_is_harmless(store: Store) -> None:
    store.create_tables()
    store.add_pages(PAGES.values())
    store.add_pages(PAGES.values())
    assert store.page(PAGE.id) == PAGE


@pytest.mark.parametrize(
    "verdict",
    [
        Verdict(value=0.2),
        Verdict(value=0.0),
        Verdict(value="yes"),
        Verdict(reason=Reason.NUMBER_NOT_FOUND, detail="121"),
    ],
)
def test_answers_are_logged(store: Store, verdict: Verdict) -> None:
    store.add_pages([PAGE])
    answer_id = store.log_answer(PAGE.id, "change?", "model", "subtract(120, 100)", verdict)
    row = store.answer(answer_id)
    assert row is not None
    assert (row["value"], row["reason"], row["detail"]) == (
        verdict.value,
        verdict.reason,
        verdict.detail,
    )
    assert row["program"] == "subtract(120, 100)"
    assert store.answer(answer_id + 1) is None


def test_an_answer_needs_a_known_page(store: Store) -> None:
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        store.log_answer("missing", "q", "model", None, Verdict(value=1.0))


def test_question_text_is_never_run_as_sql(store: Store) -> None:
    store.add_pages([PAGE])
    question = "'); DROP TABLE answers; --"
    answer_id = store.log_answer(PAGE.id, question, "model", None, Verdict(value=1.0))
    assert store.answer(answer_id)["question"] == question
