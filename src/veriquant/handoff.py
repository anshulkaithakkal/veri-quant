"""A check without an API key: another AI answers from files, and code checks the answers.

`prepare` writes the questions into a folder, and an AI writes its replies next to them.
`load` finds the replies. The questions are the ones the API would get, word for word. Nothing
in the folder is trusted: a reply can only point at figures, and the memo and the sources are read
again from where they are.

The folder also keeps the files as they were. After an edit, `prepare_again` compares them with
the files as they are now, and asks only about the numbers that the edit may have changed.
"""

import hashlib
import json
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from veriquant import check
from veriquant.library import Library, SourceFile, names_of, read_sources
from veriquant.llm import LLM
from veriquant.word import Document, read_document

QUESTIONS = "questions.md"
RECORD = "check.json"
REPORT = "report.txt"
BEFORE = "files"  # copies of the memo and the sources, as they were checked
VERSION = 2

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
    kept: dict[str, Any]  # answers from the check before it, as a reply
    after: str  # the folder of that check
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
    kept: dict[int, check.Answer] | None = None,
    after: str = "",
) -> int:
    """Write the questions, and what `load` needs to read the same files again.

    Returns how many requests there are, each of which needs a reply.
    """
    kept = kept or {}
    answers = check.as_reply(replace(answer, id=number) for number, answer in kept.items())
    requests = _requests(memo, library, answers)
    if not requests and not kept:
        raise ValueError("the memo has no numbers to check, so there is nothing to ask")
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        # Replies to an older version of the memo must not be taken for new ones.
        raise ValueError(f"{folder} is not empty: give a new folder")
    asked = questions(requests) if requests else ""
    digests = {source.path: source.sha256 for source in library.sources}
    record = {
        "version": VERSION,
        "memo": {"path": str(memo_path.resolve()), "sha256": memo_sha256},
        "sources": [
            {
                "path": str(file.path.resolve()),
                "name": file.name,
                "called": called,
                "sheet": file.sheet,
                "sha256": digests[str(file.path)],
            }
            for file, called in zip(library.files, names_of(library.files), strict=True)
        ],
        "units": units,
        "questions_sha256": _digest(asked),
        "after": after,
        "kept": answers,
    }
    folder.mkdir(parents=True, exist_ok=True)
    # The questions hold the whole memo and its sources, which nobody means to commit.
    _write(folder / ".gitignore", "*\n")
    for number, path in enumerate([memo_path, *(file.path for file in library.files)]):
        copy = _copy(folder, number, path)
        copy.parent.mkdir(parents=True)
        shutil.copyfile(path, copy)
    if asked:
        _write(folder / QUESTIONS, asked)
    _write(folder / RECORD, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    return len(requests)


def _copy(folder: Path, number: int, path: Path) -> Path:
    """Where the folder keeps a file. Two files may have the same name."""
    return folder / BEFORE / str(number) / path.name


def load(folder: Path, before: bool = False) -> Job:
    """Read a prepared check. Raises an error if the memo or a source is not the same any more.

    With `before`, the copies in the folder are read, so the files may have changed since.
    """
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
        digests = [memo_sha256, *(source["sha256"] for source in record["sources"])]
        units, asked = record["units"], record["questions_sha256"]
        kept, after = record["kept"], record["after"]
        if not all(type(figure["id"]) is int for figure in kept["figures"]):
            raise ValueError("a kept answer has no number")
        if before:
            files = [
                SourceFile(_copy(folder, number, file.path), source["called"], file.sheet)
                for number, (file, source) in enumerate(
                    zip(files, record["sources"], strict=True), 1
                )
            ]
            memo_path = _copy(folder, 0, memo_path)
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{path} cannot be used, prepare the check again: {error}") from error

    data = memo_path.read_bytes()
    paths = [memo_path, *(file.path for file in files)]
    for name, digest in dict(zip(paths, digests, strict=True)).items():
        if hashlib.sha256(name.read_bytes()).hexdigest() != digest:
            raise ValueError(
                f"{name} has changed since the questions were written: prepare again, or run "
                f'`veriquant check --again "{folder}"` to ask only about what the change affects'
            )
    library = read_sources(files, units)
    check.refuse_memo_as_source(memo_sha256, library)
    memo = read_document(data, memo_path)
    requests = _requests(memo.text, library, kept)
    if _digest(questions(requests) if requests else "") != asked:
        # The same number could have another id now, and the replies go by the old ones.
        raise ValueError(f"{folder} was made by another version of VeriQuant: prepare again")
    replies = tuple(folder / _reply_name(number) for number in range(1, len(requests) + 1))
    report = folder / REPORT
    return Job(memo_path, memo, data, memo_sha256, library, replies, kept, after, report)


def files_of(folder: Path) -> tuple[Path, list[SourceFile], str | None]:
    """Where the memo and the sources of a check are, and its --units."""
    record = json.loads((folder / RECORD).read_text(encoding="utf-8"))
    files = [
        SourceFile(Path(source["path"]), source["name"], source["sheet"])
        for source in record["sources"]
    ]
    return Path(record["memo"]["path"]), files, record["units"]


def next_folder(folder: Path) -> Path:
    """ "check-2" after "check-1", or the first one after it that does not exist."""
    name = folder.resolve().name
    match = re.fullmatch(r"(.*?)(\d+)", name)
    stem, number = (match[1], int(match[2])) if match else (f"{name}-", 1)
    while (found := folder.resolve().with_name(f"{stem}{number + 1}")).exists():
        number += 1
    return found


def _requests(memo: str, library: Library, kept: dict[str, Any]) -> list[dict[str, Any]]:
    answered = {figure["id"] for figure in kept["figures"]}
    return check.requests(memo, library, LLM(cache_dir=None), answered)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
