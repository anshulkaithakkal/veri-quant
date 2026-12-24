"""Find the report page that answers a question.

Pages are longer than the embedding model's input, so each is split into chunks and
scored by its best one. The index is exact: with a few thousand chunks, an
approximate one would save nothing worth measuring.
"""

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np

from veriquant.data import Example, Page
from veriquant.settings import HOME

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
CHUNK_CHARS = 1000
INDEX_DIR = HOME / "index"

Embed = Callable[[Sequence[str]], np.ndarray]


@dataclass(frozen=True)
class Embedder:
    """Separate functions because the model expects a prefix on queries."""

    passages: Embed
    queries: Embed


def load_embedder(model: str = EMBEDDING_MODEL) -> Embedder:
    """Load a local embedding model (downloaded on first use, about 70 MB)."""
    from fastembed import TextEmbedding

    embedding = TextEmbedding(model)
    return Embedder(
        passages=lambda texts: np.array(list(embedding.embed(texts, batch_size=32))),
        queries=lambda texts: np.array(list(embedding.query_embed(texts))),
    )


def chunks(page: Page) -> list[str]:
    """Split a page into pieces of whole lines, each starting with company and year."""
    rows = [" | ".join(row) for row in page.table]
    pieces: list[str] = []
    for lines in (page.pre_text, rows, page.post_text):
        current = ""
        for line in lines:
            if current and len(current) + len(line) > CHUNK_CHARS:
                pieces.append(current)
                current = ""
            current += line + "\n"
        if current.strip():
            pieces.append(current)
    return [f"{page.company} {page.year}\n{piece}" for piece in pieces]


class Retriever:
    def __init__(self, embedder: Embedder, index: faiss.Index, page_ids: list[str]) -> None:
        self._embedder = embedder
        self._index = index
        self._page_ids = page_ids  # page of each vector

    @classmethod
    def build(cls, embedder: Embedder, pages: Iterable[Page]) -> "Retriever":
        texts: list[str] = []
        page_ids: list[str] = []
        for page in pages:
            for text in chunks(page):
                texts.append(text)
                page_ids.append(page.id)
        vectors = _normalized(embedder.passages(texts))
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        return cls(embedder, index, page_ids)

    def save(self, directory: Path = INDEX_DIR) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, str(directory / "chunks.faiss"))
        (directory / "pages.json").write_text(json.dumps(self._page_ids), encoding="utf-8")

    @classmethod
    def load(cls, embedder: Embedder, directory: Path = INDEX_DIR) -> "Retriever":
        path = directory / "chunks.faiss"
        if not path.exists():
            raise ValueError(f"no index in {directory}: run `veriquant index` first")
        page_ids = json.loads((directory / "pages.json").read_text(encoding="utf-8"))
        return cls(embedder, faiss.read_index(str(path)), page_ids)

    def search(
        self, question: str, k: int = 5, company: str | None = None, year: int | None = None
    ) -> list[tuple[str, float]]:
        """Return up to `k` (page id, similarity) pairs, best first."""
        allowed = [
            position
            for position, page_id in enumerate(self._page_ids)
            if _matches(page_id, company, year)
        ]
        if not allowed:
            return []
        query = _normalized(self._embedder.queries([question]))
        selector = faiss.IDSelectorBatch(np.array(allowed, dtype="int64"))
        scores, positions = self._index.search(
            query, len(allowed), params=faiss.SearchParameters(sel=selector)
        )
        best: dict[str, float] = {}
        for score, position in zip(scores[0], positions[0], strict=True):
            best.setdefault(self._page_ids[position], float(score))
            if len(best) == k:
                break
        return list(best.items())


def _matches(page_id: str, company: str | None, year: int | None) -> bool:
    page_company, page_year = page_id.split("/")[:2]
    return (company is None or page_company == company.upper()) and (
        year is None or int(page_year) == year
    )


def _normalized(vectors: np.ndarray) -> np.ndarray:
    vectors = np.ascontiguousarray(vectors, dtype="float32")
    faiss.normalize_L2(vectors)
    return vectors


def recall(
    retriever: Retriever, examples: Sequence[Example], ks: Sequence[int], filtered: bool
) -> Mapping[int, float]:
    """Share of questions whose own page is among the top k results.

    With `filtered`, the search is limited to the right company and year, as when a
    user names them.
    """
    hits = dict.fromkeys(ks, 0)
    for example in examples:
        company, year = example.page.split("/")[:2]
        scope = {"company": company, "year": int(year)} if filtered else {}
        found = [page_id for page_id, _ in retriever.search(example.question, max(ks), **scope)]
        for k in ks:
            hits[k] += example.page in found[:k]
    return {k: count / len(examples) for k, count in hits.items()}
