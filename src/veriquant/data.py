"""Download, load and sample the FinQA test set.

Model inputs (`Example`) and answers (`Gold`) are separate types with separate
loaders, so code that builds prompts never holds anything it could leak.
"""

import hashlib
import json
import os
import shutil
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veriquant.settings import HOME

FINQA_COMMIT = "0f16e2867befa6840783e58be38c9efb9229d742"
DATA_DIR = HOME / "data"


@dataclass(frozen=True)
class Split:
    """One pinned FinQA file."""

    name: str
    sha256: str
    count: int

    @property
    def path(self) -> Path:
        return DATA_DIR / f"{self.name}.json"

    @property
    def url(self) -> str:
        return (
            f"https://raw.githubusercontent.com/czyssrs/FinQA/{FINQA_COMMIT}"
            f"/dataset/{self.name}.json"
        )


TEST = Split("test", "831dbfb2e785dbc227f895ce3f24046433467aec67b09db2bd6ac7692a8a30dc", 1147)
# For prompt work, so that nothing is tuned on the questions we report.
DEV = Split("dev", "a847fb7e0d61a3125a1e2909852df6b89f1ee64d2c5ff1bf689e332214deee51", 883)
SPLITS = {split.name: split for split in (TEST, DEV)}


@dataclass(frozen=True)
class Example:
    """Everything a model may see. Never add answer-derived fields here."""

    id: str
    pre_text: tuple[str, ...]
    post_text: tuple[str, ...]
    table: tuple[tuple[str, ...], ...]
    question: str

    @property
    def page(self) -> str:
        """The report page, shared by all questions about it: the id minus its suffix."""
        return self.id.rsplit("-", 1)[0]


@dataclass(frozen=True)
class Page:
    """A report page without a question. Ids look like ETR/2016/page_23.pdf."""

    id: str
    pre_text: tuple[str, ...]
    post_text: tuple[str, ...]
    table: tuple[tuple[str, ...], ...]

    @property
    def company(self) -> str:
        return self.id.split("/")[0]

    @property
    def year(self) -> int:
        return int(self.id.split("/")[1])

    def ask(self, question: str) -> Example:
        return Example(f"{self.id}-ask", self.pre_text, self.post_text, self.table, question)


@dataclass(frozen=True)
class Gold:
    """The reference answer. For evaluation and the executor sanity check only."""

    id: str
    program: str
    exe_ans: float | str  # a few FinQA answers are "yes" / "no"


def _file_sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _check_hash(path: Path, expected: str) -> None:
    actual = _file_sha256(path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {path}: expected {expected}, got {actual}")


def download(split: Split = TEST, dest: Path | None = None, url: str | None = None) -> Path:
    """Fetch a pinned split. `dest` is only ever created from verified content."""
    dest = dest or split.path
    url = url or split.url
    if dest.exists():
        _check_hash(dest, split.sha256)
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    try:
        with (
            urllib.request.urlopen(url, timeout=60) as response,
            tmp.open("wb") as out,
        ):
            shutil.copyfileobj(response, out)
        _check_hash(tmp, split.sha256)
        count = len(_read_records(tmp))
        if count != split.count:
            raise ValueError(f"expected {split.count} records, got {count}")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def _require(obj: Any, key: str, where: str) -> Any:
    if not isinstance(obj, dict) or key not in obj:
        raise ValueError(f"{where}: missing required key {key!r}")
    return obj[key]


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected a string, got {type(value).__name__}")
    return value


def _texts(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected a list, got {type(value).__name__}")
    return tuple(_text(item, where) for item in value)


def _read_records(path: Path) -> list[dict[str, Any]]:
    """Read the raw records and check that every one has a unique string id."""
    with path.open(encoding="utf-8") as file:
        records = json.load(file)
    if not isinstance(records, list):
        raise ValueError(f"{path}: expected a JSON list of records")

    seen: set[str] = set()
    for index, record in enumerate(records):
        where = f"{path} record {index}"
        record_id = _text(_require(record, "id", where), f"{where} id")
        if record_id in seen:
            raise ValueError(f"{where}: duplicate id {record_id!r}")
        seen.add(record_id)
    return records


def load_examples(path: Path = TEST.path) -> list[Example]:
    """Load model inputs. Reads an explicit allowlist of keys and nothing else."""
    examples = []
    for record in _read_records(path):
        where = record["id"]
        table = _require(record, "table", where)
        if not isinstance(table, list):
            raise ValueError(f"{where} table: expected a list of rows")
        question = _require(_require(record, "qa", where), "question", where)
        examples.append(
            Example(
                id=record["id"],
                pre_text=_texts(_require(record, "pre_text", where), f"{where} pre_text"),
                post_text=_texts(_require(record, "post_text", where), f"{where} post_text"),
                table=tuple(_texts(row, f"{where} table") for row in table),
                question=_text(question, f"{where} question"),
            )
        )
    return examples


def load_pages(path: Path = TEST.path) -> dict[str, Page]:
    """Load the distinct report pages, keyed by page id."""
    return {e.page: Page(e.page, e.pre_text, e.post_text, e.table) for e in load_examples(path)}


def load_gold(path: Path = TEST.path) -> dict[str, Gold]:
    """Load reference programs and answers, keyed by id."""
    gold = {}
    for record in _read_records(path):
        where = record["id"]
        qa = _require(record, "qa", where)
        answer = _require(qa, "exe_ans", where)
        if isinstance(answer, bool) or not isinstance(answer, int | float | str):
            raise ValueError(f"{where} exe_ans: unexpected value {answer!r}")
        gold[where] = Gold(
            id=where,
            program=_text(_require(qa, "program", where), f"{where} program"),
            exe_ans=answer if isinstance(answer, str) else float(answer),
        )
    return gold


def sample_examples(examples: Sequence[Example], n: int, seed: int) -> list[Example]:
    """Pick `n` examples, ordered by sha256("seed:id").

    The order depends only on the seed and the ids, so it is the same on every
    Python version and for any input order, and a smaller sample is a prefix of
    a larger one (cached LLM responses stay useful when N grows).
    """
    if not 1 <= n <= len(examples):
        raise ValueError(f"n must be between 1 and {len(examples)}, got {n}")
    return sorted(
        examples,
        key=lambda e: hashlib.sha256(f"{seed}:{e.id}".encode()).hexdigest(),
    )[:n]


def sample(n: int, seed: int, path: Path = TEST.path) -> list[Example]:
    """Load the dataset and return a seeded sample of `n` examples."""
    return sample_examples(load_examples(path), n, seed)
