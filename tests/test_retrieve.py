from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from veriquant.data import Page, load_examples, load_pages
from veriquant.retrieve import CHUNK_CHARS, Embedder, Retriever, chunks, recall

FIXTURE = Path(__file__).parent / "fixtures" / "mini_finqa.json"
WORDS = ["revenue", "cost", "income", "assets", "debt", "note"]


def count_words(texts: Sequence[str]) -> np.ndarray:
    return np.array([[text.count(word) + 0.01 for word in WORDS] for text in texts])


EMBEDDER = Embedder(passages=count_words, queries=count_words)


@pytest.fixture
def retriever() -> Retriever:
    return Retriever.build(EMBEDDER, load_pages(FIXTURE).values())


def test_finds_the_page(retriever: Retriever) -> None:
    results = retriever.search("what was the average cost?", k=2)
    assert results[0][0] == "BBB/2018/page_7.pdf"
    assert len(results) == 2
    assert results[0][1] >= results[1][1]


def test_each_page_is_returned_once(retriever: Retriever) -> None:
    found = [page_id for page_id, _ in retriever.search("revenue", k=50)]
    assert sorted(found) == sorted(load_pages(FIXTURE))


def test_filters(retriever: Retriever) -> None:
    question = "what was the average cost?"
    assert [p for p, _ in retriever.search(question, company="aaa")] == ["AAA/2019/page_1.pdf"]
    assert [p for p, _ in retriever.search(question, year=2016)] == ["DDD/2016/page_9.pdf"]
    assert retriever.search(question, company="AAA", year=2016) == []


def test_saved_index_gives_the_same_results(retriever: Retriever, tmp_path: Path) -> None:
    retriever.save(tmp_path)
    loaded = Retriever.load(EMBEDDER, tmp_path)
    assert loaded.search("total debt") == retriever.search("total debt")


def test_missing_index_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="veriquant index"):
        Retriever.load(EMBEDDER, tmp_path)


def test_chunks_keep_every_line() -> None:
    lines = tuple(f"sentence {n} " + "x" * 90 for n in range(40))
    page = Page("ACME/2020/page_1.pdf", lines, (), (("row", "1"),))
    pieces = chunks(page)
    assert all(piece.startswith("ACME 2020\n") for piece in pieces)
    assert all(len(piece) < CHUNK_CHARS + 150 for piece in pieces)
    assert all(any(line in piece for piece in pieces) for line in (*lines, "row | 1"))


def test_recall(retriever: Retriever) -> None:
    examples = load_examples(FIXTURE)
    scores = recall(retriever, examples, ks=(1, 5), filtered=False)
    assert 0 < scores[1] <= scores[5] == 1.0
    assert recall(retriever, examples, ks=(1,), filtered=True) == {1: 1.0}
