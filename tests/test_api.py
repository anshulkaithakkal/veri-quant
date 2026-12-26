from pathlib import Path

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from fakes import FakeClient
from test_retrieve import EMBEDDER
from veriquant.api import create_app
from veriquant.data import load_pages
from veriquant.llm import LLM
from veriquant.retrieve import Retriever
from veriquant.store import Store

PAGES = load_pages(Path(__file__).parent / "fixtures" / "mini_finqa.json")


@pytest.fixture
def claude() -> FakeClient:
    return FakeClient('{"program": "divide(25, 200)"}')


@pytest.fixture
def http(store: Store, claude: FakeClient) -> TestClient:
    store.add_pages(PAGES.values())
    retriever = Retriever.build(EMBEDDER, PAGES.values())
    return TestClient(create_app(store, retriever, LLM(cache_dir=None, client=claude)))


def test_ask_finds_the_page_and_logs_the_answer(http: TestClient) -> None:
    question = {"question": "what share of assets is current?", "company": "DDD", "year": 2016}
    response = http.post("/ask", json=question)
    assert response.status_code == 201
    body = response.json()
    assert (body["page_id"], body["value"], body["reason"]) == ("DDD/2016/page_9.pdf", 0.125, None)
    assert http.get(f"/answers/{body['id']}").json() == body


def test_declined_answers_say_why(http: TestClient, claude: FakeClient) -> None:
    claude.texts = ['{"program": "divide(26, 200)"}']
    body = http.post("/ask", json={"question": "share?", "page_id": "DDD/2016/page_9.pdf"}).json()
    assert (body["value"], body["reason"], body["detail"]) == (None, "number_not_found", "26")


def test_yes_no_answer(http: TestClient, claude: FakeClient) -> None:
    claude.texts = ['{"program": "greater(30, 10)"}']
    question = {"question": "income higher?", "company": "CCC", "year": 2017}
    body = http.post("/ask", json=question).json()
    assert (body["page_id"], body["value"]) == ("CCC/2017/page_3.pdf", "yes")


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"question": "what?", "page_id": "missing"}, 404),
        ({"question": "what?", "company": "ZZZ", "year": 2017}, 404),
        ({"question": "what?"}, 422),
        ({"question": "what?", "company": "AAA"}, 422),
        ({"question": ""}, 422),
        ({"question": "x" * 501}, 422),
        ({}, 422),
    ],
)
def test_bad_requests_never_reach_the_model(
    http: TestClient, claude: FakeClient, body: dict, status: int
) -> None:
    assert http.post("/ask", json=body).status_code == status
    assert claude.requests == []


class PagesOnly:
    """Enough of a store for a question that never gets an answer, so no database is needed."""

    page = staticmethod(PAGES.get)


@pytest.mark.parametrize(
    "error",
    [
        anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.com")),
        TypeError("Could not resolve authentication method"),
        AttributeError("not a Claude reply"),
    ],
)
def test_model_outage_is_a_bad_gateway(claude: FakeClient, error: Exception) -> None:
    def fail(**_: object) -> None:
        raise error

    claude.messages.create = fail
    app = create_app(PagesOnly(), None, LLM(cache_dir=None, client=claude))
    question = {"question": "debt?", "page_id": "EEE/2015/page_2.pdf"}
    assert TestClient(app).post("/ask", json=question).status_code == 502


def test_search(http: TestClient, claude: FakeClient) -> None:
    hits = http.get("/search", params={"question": "what was total debt?", "k": 2}).json()
    assert hits[0]["page_id"] == "EEE/2015/page_2.pdf"
    assert len(hits) == 2
    assert claude.requests == []


def test_unknown_answer(http: TestClient) -> None:
    assert http.get("/answers/999999").status_code == 404


def test_health(http: TestClient, store: Store) -> None:
    assert http.get("/health").status_code == 200
    store.close()
    assert http.get("/health").status_code == 503
