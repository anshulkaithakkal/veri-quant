"""The AI tool connection, through the mcp package's own client and a real child process."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from fakes import FakeClient
from test_check import INCOME, NOTES, entry
from veriquant import cli, mcp_server
from veriquant.llm import LLM
from veriquant.mcp_server import MAX_RESULT, NOT_FINISHED, Checker

mcp = pytest.importorskip("mcp")
FAKE_SERVER = Path(__file__).parent / "mcp_fake_server.py"
MEMO = "Net income was $33.8 million in 2024. Rent was $5.0 million. Revenue was $431.0 million."
FIGURES = [
    entry(1, "$33.8 million", "A5.3", verdict="contradicted"),
    entry(3, "$5.0 million", verdict="unclear", description="unsure"),
    entry(4, "$431.0 million", "A1.3"),
]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    (tmp_path / "income.csv").write_text(INCOME, encoding="utf-8")
    (tmp_path / "notes.txt").write_text(NOTES, encoding="utf-8")
    (tmp_path / "memo.md").write_text(MEMO, encoding="utf-8")
    return tmp_path


def talk(
    folder: Path,
    arguments: list[str],
    conversation: Callable[[Any], Awaitable[None]],
) -> None:
    """Start a server as a child process and talk to it."""
    server = mcp.StdioServerParameters(
        command=sys.executable,
        args=arguments,
        cwd=folder,
        # Nothing real can be reached, whatever this computer is signed in to.
        env={
            "VERIQUANT_HOME": str(folder / "home"),
            "ANTHROPIC_BASE_URL": "http://127.0.0.1:9",
            "ANTHROPIC_API_KEY": "not-a-key",
            "PYTHONPATH": str(FAKE_SERVER.parent),
        },
    )

    async def session() -> None:
        async with mcp.Client(server, read_timeout_seconds=60) as client:
            await conversation(client)

    asyncio.run(session())


def fake(folder: Path, *replies: str, max_cost: float = 0.5) -> list[str]:
    (folder / "replies.json").write_text(json.dumps(replies), encoding="utf-8")
    return [str(FAKE_SERVER), str(folder / "replies.json"), str(max_cost)]


REAL = ["-c", "import sys; from veriquant.cli import main; sys.exit(main(['mcp']))"]


def test_a_check_over_stdio(folder: Path) -> None:
    async def conversation(client: Any) -> None:
        (tool,) = (await client.list_tools()).tools
        assert tool.name == "check_numbers"
        assert "costs the user money" in tool.description
        assert set(tool.input_schema["properties"]) == {
            "source_paths",
            "memo_path",
            "memo_text",
            "units",
        }
        assert tool.input_schema["required"] == ["source_paths"]

        sources = [str(folder / "income.csv"), str(folder / "notes.txt")]
        arguments = {"memo_path": str(folder / "memo.md"), "source_paths": sources}
        result = await client.call_tool("check_numbers", arguments)
        assert not result.is_error
        data = result.structured_content
        assert json.loads(result.content[0].text) == data
        assert list(data)[:3] == ["all_proven", "summary", "rule"]
        assert data["all_proven"] is False
        assert data["summary"] == (
            "2 of 3 numbers need your eyes: 1 wrong, 1 can't be proven. 1 proven. "
            "1 number not checked."
        )
        assert [found["status"] for found in data["results"]] == ["wrong", "cant_prove", "proven"]
        assert [source["name"] for source in data["sources"]] == ["income", "notes"]

    talk(folder, fake(folder, json.dumps({"figures": FIGURES})), conversation)


def test_failures_say_that_nothing_is_verified(folder: Path) -> None:
    income = str(folder / "income.csv")
    bad = [
        ({"memo_text": MEMO, "source_paths": []}, "at least one"),
        ({"source_paths": [income]}, "either memo_path or memo_text"),
        ({"memo_text": "x", "memo_path": "y", "source_paths": [income]}, "either memo_path"),
        ({"memo_text": MEMO, "source_paths": ["income.csv"]}, "full path"),
        ({"memo_path": "memo.md", "source_paths": [income]}, "full path"),
        ({"memo_text": MEMO, "source_paths": [str(folder / "missing.csv")]}, "missing.csv"),
        ({"memo_text": MEMO, "source_paths": [str(folder / "a.env")]}, "must be one of .csv"),
        ({"memo_path": income, "source_paths": [income]}, "a memo must be one of"),
        ({"memo_text": MEMO, "source_paths": [str(folder / "memo.md")]}, "the memo itself"),
        ({"memo_text": MEMO, "source_paths": [income]}, "not usable"),  # the reply is no JSON
        ({"memo_text": MEMO, "source_paths": [income]}, "failed unexpectedly"),  # no reply left
    ]

    async def conversation(client: Any) -> None:
        for arguments, message in bad:
            result = await client.call_tool("check_numbers", arguments)
            assert result.is_error, arguments
            assert result.content[0].text.startswith(NOT_FINISHED)
            assert message in result.content[0].text
            assert result.structured_content is None
        # Arguments that do not fit the schema are refused before the tool runs.
        for arguments in ({}, {"memo_text": MEMO, "source_paths": [income], "units": "dozens"}):
            assert (await client.call_tool("check_numbers", arguments)).is_error

    talk(folder, fake(folder, "not json"), conversation)


def test_the_caller_cannot_raise_the_cost_limit(folder: Path) -> None:
    reply = json.dumps({"figures": FIGURES})

    async def conversation(client: Any) -> None:
        arguments = {"memo_text": MEMO, "source_paths": [str(folder / "income.csv")]}
        first = await client.call_tool("check_numbers", arguments | {"max_cost": 100})
        assert first.structured_content["cost_usd"] == pytest.approx(0.0091)
        # The limit is for all checks together, so asking again does not help.
        second = await client.call_tool("check_numbers", arguments | {"max_cost": 100})
        data = second.structured_content
        assert data["all_proven"] is False
        assert {found["reason_code"] for found in data["results"]} == {"cost_limit"}
        assert "Only the user can raise it" in data["note"]
        assert data["cost_usd"] == 0

    talk(folder, fake(folder, reply, reply, max_cost=0.012), conversation)


def test_the_real_command(folder: Path) -> None:
    """Only what needs no model: this must never reach the API."""

    async def conversation(client: Any) -> None:
        assert [tool.name for tool in (await client.list_tools()).tools] == ["check_numbers"]
        arguments = {"memo_text": "Sales doubled.", "source_paths": [str(folder / "income.csv")]}
        data = (await client.call_tool("check_numbers", arguments)).structured_content
        assert data["all_proven"] is False
        assert data["summary"].startswith("No numbers to check.")

    talk(folder, REAL, conversation)


# --- without a child process --------------------------------------------------


def test_a_long_result_keeps_everything_that_is_not_proven(folder: Path) -> None:
    count = 100
    memo = "Revenue was $431.0 million.\n\n" * (count - 1) + "Revenue was $500.0 million."
    replies = []
    for first in range(1, count + 1, 15):
        figures = [
            entry(id, "$431.0 million", "A1.3")
            if id < count
            else entry(id, "$500.0 million", "A1.3", verdict="contradicted")
            for id in range(first, min(first + 15, count + 1))
        ]
        replies.append(json.dumps({"figures": figures}))
    checker = Checker(LLM(cache_dir=None, client=FakeClient(*replies)))
    data = checker.run([str(folder / "income.csv")], memo_text=memo)
    assert len(json.dumps(data)) < MAX_RESULT
    assert "shortened" in data
    wrong, *proven = data["results"]
    assert wrong["status"] == "wrong"
    assert wrong["cells"][0]["raw"] == "431.0"
    assert len(proven) == count - 1
    assert set(proven[0]) == {"id", "status", "line", "number"}


def test_setup_prints_a_line_to_copy(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["mcp", "--setup", "--max-cost", "2"]) == 0
    line = capsys.readouterr().out
    assert line.startswith("claude mcp add --transport stdio --scope user veriquant -- ")
    assert line.endswith(" mcp --max-cost 2.0\n")


def test_paths_with_spaces_are_quoted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_server.shutil, "which", lambda *_, **__: "/my tools/veriquant")
    quote = '"' if sys.platform == "win32" else "'"
    assert f"-- {quote}/my tools/veriquant{quote} mcp" in mcp_server.setup_command([])


def test_the_optional_part_is_named_if_it_is_missing() -> None:
    code = (
        "import sys; sys.modules['mcp'] = None\n"
        "from veriquant.cli import main\n"
        "sys.exit(main(['mcp']))"
    )
    environment = {**os.environ, "PYTHONUTF8": "1"}
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=environment, timeout=60
    )
    assert done.returncode == 1
    assert "veriquant[mcp]" in done.stderr
    assert done.stdout == ""


def test_the_memo_cannot_be_its_own_source(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    memo = str(folder / "memo.md")
    assert cli.main(["check", memo, "--source", memo]) == 1
    assert "is the memo itself" in capsys.readouterr().err
