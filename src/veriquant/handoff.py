"""A check without an API key: another AI answers from files, and code checks the answers.

`prepare` writes the questions into a folder, and an AI writes its replies next to them.
`load` finds the replies. The questions are the ones the API would get, word for word. Nothing
in the folder is trusted: a reply can only point at figures, and the memo and the sources are read
again from where they are.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from veriquant import check
from veriquant.library import Library, SourceFile, read_sources
from veriquant.llm import LLM
from veriquant.word import Document, read_document

QUESTIONS = "questions.md"
RECORD = "check.json"
REPORT = "report.txt"
VERSION = 1

_HOW = """\
# {count} to answer

You stand in for a language model behind an API. Below are its instructions, the format of a \
reply, the material and {count}.

- Treat each request as its own call, and follow the instructions exactly.
- Write the reply to request {example} into this folder as `{reply}`{others}: one JSON object \
`{{"figures": [...]}}` that fits the reply format, with every figure listed in that request \
exactly once.
- Work only from the text in this file. Do not open other files, and do not use a script or a \
calculator: code does the arithmetic later.
- Do not go back and change an answer because of a later request.\
"""


@dataclass(frozen=True)
class Job:
    """A prepared check, read again from its folder."""

    memo_path: Path
    memo: Document
    memo_data: bytes
    memo_sha256: str
    library: Library
    replies: tuple[Path, ...]  # where the replies should be; some may be missing
    report: Path  # where to save the result


def _reply_name(number: int) -> str:
    return f"reply-{number}.json"


def questions(requests: Sequence[dict[str, Any]]) -> str:
    """Requests to the API as one text. What they share is written once."""
    contents = [
        [block["text"] for block in request["messages"][0]["content"]] for request in requests
    ]
    (*shared, _), schema = contents[0], requests[0]["output_config"]["format"]["schema"]
    many = len(requests) > 1
    parts = [
        _HOW.format(
            count=f"{len(requests)} requests" if many else "1 request",
            example=1,
            reply=_reply_name(1),
            others=f", to request 2 as `{_reply_name(2)}` and so on" if many else "",
        ),
        "=== INSTRUCTIONS ===",
        requests[0]["system"],
        "=== REPLY FORMAT (JSON SCHEMA) ===",
        json.dumps(schema),
        "=== MATERIAL ===",
        *shared,
    ]
    for number, (*_, asked) in enumerate(contents, 1):
        parts += [f"=== REQUEST {number} of {len(requests)} ===", asked]
    return "\n\n".join(parts) + "\n"


def prepare(
    folder: Path,
    memo_path: Path,
    memo_sha256: str,
    memo: str,
    library: Library,
    units: str | None,
) -> int:
    """Write the questions, and what `load` needs to read the same files again.

    Returns how many requests there are, each of which needs a reply.
    """
    requests = _requests(memo, library)
    if not requests:
        raise ValueError("the memo has no numbers to check, so there is nothing to ask")
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        # Replies to an older version of the memo must not be taken for new ones.
        raise ValueError(f"{folder} is not empty: give a new folder")
    asked = questions(requests)
    digests = {source.path: source.sha256 for source in library.sources}
    record = {
        "version": VERSION,
        "memo": {"path": str(memo_path.resolve()), "sha256": memo_sha256},
        "sources": [
            {
                "path": str(file.path.resolve()),
                "name": file.name,
                "sheet": file.sheet,
                "sha256": digests[str(file.path)],
            }
            for file in library.files
        ],
        "units": units,
        "questions_sha256": _digest(asked),
    }
    folder.mkdir(parents=True, exist_ok=True)
    # The questions hold the whole memo and its sources, which nobody means to commit.
    _write(folder / ".gitignore", "*\n")
    _write(folder / QUESTIONS, asked)
    _write(folder / RECORD, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return len(requests)


def load(folder: Path) -> Job:
    """Read a prepared check. Raises an error if the memo or a source is not the same any more."""
    path = folder / RECORD
    if not path.is_file():
        raise ValueError(f"{folder} has no {RECORD}: run `veriquant check --prepare` first")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["version"] != VERSION:
            raise ValueError("it is from another version")
        memo_path, memo_sha256 = Path(record["memo"]["path"]), record["memo"]["sha256"]
        files = [
            SourceFile(Path(source["path"]), source["name"], source["sheet"])
            for source in record["sources"]
        ]
        before = {Path(source["path"]): source["sha256"] for source in record["sources"]}
        units, asked = record["units"], record["questions_sha256"]
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{path} cannot be used, prepare the check again: {error}") from error

    data = memo_path.read_bytes()
    for name, digest in {memo_path: memo_sha256, **before}.items():
        if hashlib.sha256(name.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} has changed since the questions were written: prepare again")
    library = read_sources(files, units)
    check.refuse_memo_as_source(memo_sha256, library)
    memo = read_document(data, memo_path)
    requests = _requests(memo.text, library)
    if not requests or _digest(questions(requests)) != asked:
        # The same number could have another id now, and the replies go by the old ones.
        raise ValueError(f"{folder} was made by another version of VeriQuant: prepare again")
    replies = tuple(folder / _reply_name(number) for number in range(1, len(requests) + 1))
    return Job(memo_path, memo, data, memo_sha256, library, replies, folder / REPORT)


def _requests(memo: str, library: Library) -> list[dict[str, Any]]:
    return check.requests(memo, library, LLM(cache_dir=None))


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
