"""Postgres storage for report pages and a log of every answer."""

from collections.abc import Iterable
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from veriquant.data import Page
from veriquant.verify import Verdict

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    id        text PRIMARY KEY,
    company   text NOT NULL,
    year      integer NOT NULL,
    pre_text  jsonb NOT NULL,
    post_text jsonb NOT NULL,
    cells     jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS answers (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    page_id    text NOT NULL REFERENCES pages,
    question   text NOT NULL,
    model      text NOT NULL,
    program    text,
    value      jsonb,
    reason     text,
    detail     text NOT NULL,
    -- an answer is either a value or a reason for not giving one
    CHECK ((value IS NULL) <> (reason IS NULL))
);
"""


class Store:
    def __init__(self, url: str) -> None:
        self._pool = ConnectionPool(url, min_size=1, open=True, kwargs={"row_factory": dict_row})

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._pool.close()

    def ping(self) -> None:
        """Raise if the database cannot be reached."""
        with self._pool.connection(timeout=2) as connection:
            connection.execute("SELECT 1")

    def create_tables(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(SCHEMA)

    def add_pages(self, pages: Iterable[Page]) -> None:
        """Insert pages, leaving any that are already stored unchanged."""
        rows = [
            (p.id, p.company, p.year, Jsonb(p.pre_text), Jsonb(p.post_text), Jsonb(p.table))
            for p in pages
        ]
        with self._pool.connection() as connection, connection.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO pages (id, company, year, pre_text, post_text, cells)"
                " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                rows,
            )

    def page(self, page_id: str) -> Page | None:
        with self._pool.connection() as connection:
            row = connection.execute("SELECT * FROM pages WHERE id = %s", (page_id,)).fetchone()
        if row is None:
            return None
        return Page(
            id=row["id"],
            pre_text=tuple(row["pre_text"]),
            post_text=tuple(row["post_text"]),
            table=tuple(tuple(cells) for cells in row["cells"]),
        )

    def log_answer(
        self, page_id: str, question: str, model: str, program: str | None, verdict: Verdict
    ) -> int:
        """Record an answer or abstention and return its id."""
        value = None if verdict.value is None else Jsonb(verdict.value)
        with self._pool.connection() as connection:
            row = connection.execute(
                "INSERT INTO answers (page_id, question, model, program, value, reason, detail)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (page_id, question, model, program, value, verdict.reason, verdict.detail),
            ).fetchone()
        return row["id"]

    def answer(self, answer_id: int) -> dict[str, Any] | None:
        with self._pool.connection() as connection:
            return connection.execute(
                "SELECT * FROM answers WHERE id = %s", (answer_id,)
            ).fetchone()
