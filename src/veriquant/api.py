"""HTTP API: ask a question, look up a logged answer."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Self

import anthropic
from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator

from veriquant.generate import generate
from veriquant.llm import LLM, CredentialsError
from veriquant.retrieve import Retriever, load_embedder
from veriquant.store import Store
from veriquant.verify import verify


class Question(BaseModel):
    """A question and the report it is about: a page, or a company and year.

    Searching every report finds the right page first only about half the time, and
    the verifier cannot notice an answer from the wrong report. Use /search to look
    for a page when the company or year is unknown.
    """

    question: str = Field(min_length=3, max_length=500)
    page_id: str | None = Field(None, max_length=100)
    company: str | None = Field(None, max_length=10, description="Ticker, e.g. ETR")
    year: int | None = Field(None, description="Fiscal year of the report")

    @model_validator(mode="after")
    def _names_a_report(self) -> Self:
        if self.page_id is None and (self.company is None or self.year is None):
            raise ValueError("give page_id, or both company and year")
        return self


class Hit(BaseModel):
    page_id: str
    score: float


class Answer(BaseModel):
    """`value` is null when VeriQuant declined to answer; `reason` then says why."""

    id: int
    created_at: datetime
    page_id: str
    question: str
    model: str
    program: str | None
    value: float | str | None
    reason: str | None
    detail: str


def create_app(store: Store, retriever: Retriever, llm: LLM) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        store.close()

    app = FastAPI(title="VeriQuant", lifespan=lifespan)

    @app.get("/health")
    def health(response: Response) -> dict[str, str]:
        try:
            store.ping()
        except Exception:
            response.status_code = 503
            return {"status": "database unavailable"}
        return {"status": "ok"}

    @app.get("/search")
    def search(
        question: Annotated[str, Query(min_length=3, max_length=500)],
        company: str | None = None,
        year: int | None = None,
        k: Annotated[int, Query(ge=1, le=20)] = 5,
    ) -> list[Hit]:
        found = retriever.search(question, k, company, year)
        return [Hit(page_id=page_id, score=score) for page_id, score in found]

    @app.post("/ask", status_code=201)
    def ask(body: Question) -> Answer:
        page_id = body.page_id
        if page_id is None:
            found = retriever.search(body.question, 1, body.company, body.year)
            if not found:
                raise HTTPException(404, "no report for that company and year")
            page_id = found[0][0]
        page = store.page(page_id)
        if page is None:
            raise HTTPException(404, f"no page {page_id!r}")

        example = page.ask(body.question)
        try:
            program = generate(llm, example)
        except (anthropic.APIError, CredentialsError) as error:
            raise HTTPException(502, "the language model is unavailable") from error
        verdict = verify(program, example)
        answer_id = store.log_answer(page_id, body.question, llm.model, program, verdict)
        return Answer.model_validate(store.answer(answer_id))

    @app.get("/answers/{answer_id}")
    def answer(answer_id: Annotated[int, Field(ge=1, lt=2**63)]) -> Answer:
        row = store.answer(answer_id)
        if row is None:
            raise HTTPException(404, "no such answer")
        return Answer.model_validate(row)

    return app


def from_environment() -> FastAPI:
    """Entry point for `uvicorn --factory`."""
    store = Store(os.environ["DATABASE_URL"])
    return create_app(store, Retriever.load(load_embedder()), LLM())
