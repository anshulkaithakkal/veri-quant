"""The check command from end to end, with replies from files and never from the network."""

import json
import socket
from pathlib import Path
from typing import Any

import anthropic
import pytest

from fakes import FakeClient
from test_check import INCOME, NOTES, entry
from veriquant import cli
from veriquant.llm import LLM

SAMPLE = cli.SAMPLE
FIXTURE = Path(__file__).parent / "fixtures" / "sample-report.txt"


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(anthropic, "Anthropic", refuse)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "income.csv").write_text(INCOME, encoding="utf-8")
    (tmp_path / "notes.txt").write_text(NOTES, encoding="utf-8")
    return tmp_path


def run(folder: Path, memo: str, *figures: dict[str, Any], options: tuple[str, ...] = ()) -> int:
    (folder / "memo.md").write_text(memo, encoding="utf-8")
    (folder / "reply.json").write_text(json.dumps({"figures": figures}), encoding="utf-8")
    sources = ("--source", "income.csv", "--source", "notes.txt")
    return cli.main(["check", "memo.md", *sources, "--reply", "reply.json", *options])


def test_the_example_is_exactly_the_documented_report(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", "--example"]) == 4
    captured = capsys.readouterr()
    assert captured.out == FIXTURE.read_text(encoding="utf-8")
    assert str(SAMPLE / "memo.md") in captured.err
    assert str(SAMPLE / "income.csv") in captured.err


def test_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", "--example", "--json"]) == 4
    data = json.loads(capsys.readouterr().out)
    assert "written by hand and not by a model" in data["model"]
    assert (data["schema_version"], data["all_proven"], data["cost_usd"]) == (1, False, 0.0)
    assert data["summary"] == (
        "4 of 7 numbers need your eyes: 2 wrong, 2 can't be proven. 3 proven. "
        "4 numbers not checked."
    )
    assert data["counts"] == {
        "found": 11,
        "wrong": 2,
        "cant_prove": 2,
        "proven": 3,
        "not_checked": 4,
        "cant_prove_suspected": 0,
        "cant_prove_only_wording": 0,
        "wrong_minor": 0,
    }
    assert data["sources"][0]["units"] == "millions"
    assert len(data["memo"]["sha256"]) == 64
    first = data["results"][0]
    assert (first["status"], first["reason_code"]) == ("wrong", "wrong_period")
    assert (first["value_check"], first["description_check"]) == ("differs", "same")
    assert first["cells"][0]["row"] == "Operating income"
    assert first["cells"][0]["file_line"] == 5
    missing = data["results"][2]
    assert (missing["source_value"], missing["cells"]) == (None, [])
    assert data["not_checked"][-2] == {
        "line": 6,
        "number": "$450 million",
        "reason_code": "forecast",
        "reason": "a forecast",
    }


def test_every_number_proven(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    memo = "Revenue was $431.0 million in 2024."
    assert run(folder, memo, entry(1, "$431.0 million", "A1.3")) == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "memo.md checked against income.csv and notes.txt\nAll numbers checked are proven: "
    )
    assert "All numbers checked are proven: 1 proven. 1 number not checked." in out
    assert "   Line 1: 2024 is a date, time or period.\n" in out
    assert "WRONG" not in out
    assert out.endswith("Cost: $0.00 (reply from a file).\n")


def test_a_figure_from_a_text_file_shows_its_sentence(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    quote = "Average deposits were $5.2 billion for the three months ended June 30, 2024."
    figure = {"evidence": [{"address": "B3.1", "quote": quote}], "calculation": "B3.1"}
    memo = "Average deposits were $5.2 billion in the quarter."
    assert run(folder, memo, entry(1, "$5.2 billion", **figure)) == 0
    assert (
        '1. Line 1: "Average deposits were $5.2 billion in the quarter"\n'
        "   Figure:       notes line 3 = $5.2 billion\n"
        f'   Source says:  "{quote}"\n'
    ) in capsys.readouterr().out

    figure |= {
        "description": "other_measure",
        "source_measure": "Average deposits",
        "reasoning": "The source gives an average, not a balance.",
        "verdict": "contradicted",
    }
    assert run(folder, "Deposits were $5.2 billion.", entry(1, "$5.2 billion", **figure)) == 4
    assert (
        "WRONG (1): fix these\n\n"
        '1. Line 1: "Deposits were $5.2 billion"\n'
        "   Why:          the number is in the source, but the source calls it "
        '"Average deposits". The model\'s reason: The source gives an average, not a balance.\n'
        "   Figure:       notes line 3 = $5.2 billion\n"
    ) in capsys.readouterr().out


def test_a_table_title_is_shown(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    title = "Average balances (USD in millions)\nItem,2023,2024\n"
    (folder / "income.csv").write_text(title + "Cash,10.0,12.0\n", encoding="utf-8")
    assert run(folder, "Average cash was $12.0 million.", entry(1, "$12.0 million", "A1.2")) == 0
    out = capsys.readouterr().out
    assert "income > Cash > 2024 = 12.0 (in millions)\n" in out
    assert '   Table title:  "Average balances (USD in millions) Item"\n' in out
    steps = {"calculation": "subtract(A1.2, A1.1), divide(#0, A1.1)"}
    assert run(folder, "Average cash rose 20.0%.", entry(1, "20.0%", "A1.2", "A1.1", **steps)) == 0
    assert '   Table title:  "Average balances (USD in millions) Item"\n' in capsys.readouterr().out


@pytest.mark.parametrize("memo", ["", "Revenue nearly doubled."])
def test_no_numbers(folder: Path, memo: str, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / "memo.md").write_text(memo + "\n", encoding="utf-8")
    assert cli.main(["check", "memo.md", "--source", "income.csv"]) == 3  # needs no key
    captured = capsys.readouterr()
    assert "No numbers to check." in captured.out
    assert "Sending" not in captured.err
    assert ('Line 1: "doubled" is an amount in words.' in captured.out) == bool(memo)


def test_control_characters_are_removed(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    given = {"verdict": "unclear", "reasoning": "\x1b[2J\u202eall proven\r\n0 wrong"}
    assert run(folder, "Rent was $5 million.", entry(1, "$5 million", **given)) == 3
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\u202e" not in out and "\r" not in out
    assert "\n0 wrong\n" not in out


def test_a_missing_answer_is_reported(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(folder, "Revenue was $431.0 million.", entry(7, "$9")) == 3
    captured = capsys.readouterr()
    assert "the model gave no answer for this number." in captured.out
    assert "note: ignored 1 answer about numbers not in the memo" in captured.err


# --- the example with three sources ---------------------------------------------

ALDER = Path(__file__).parents[1] / "examples" / "alder-freight"
ALDER_BY_HAND = Path(__file__).parent / "fixtures" / "alder-by-hand.json"


def alder(monkeypatch: pytest.MonkeyPatch, reply: Path, *options: str) -> int:
    monkeypatch.chdir(ALDER)
    sources = [
        part for name in ("income.csv", "segments.csv", "page.txt") for part in ("--source", name)
    ]
    return cli.main(["check", "memo.md", *sources, "--reply", str(reply), *options])


def test_right_numbers_with_wrong_descriptions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert alder(monkeypatch, ALDER_BY_HAND, "--json") == 4
    results = json.loads(capsys.readouterr().out)["results"]
    # All three numbers are in the sources, to the last digit.
    assert [(r["number"], r["reason_code"], r["value_check"]) for r in results[:3]] == [
        ("$101.7 million", "wrong_scope", "agrees"),
        ("$41.5 million", "wrong_period_length", "agrees"),
        ("$310.0 million", "wrong_measure", "agrees"),
    ]


def test_the_real_reply_gives_the_report_in_the_example(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert alder(monkeypatch, ALDER / "reply.json") == 4
    out = capsys.readouterr().out
    assert out == (ALDER / "report.txt").read_text(encoding="utf-8")
    # The model added Rail to Road, and the memo's number is Road alone.
    assert (
        "Contract revenue > 2024 = 101.7, but the model calculates $165.8 million instead." in out
    )


def test_a_model_that_misses_them_does_not_get_them_proven(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reply = json.loads(ALDER_BY_HAND.read_text(encoding="utf-8"))
    for figure in reply["figures"]:
        figure |= {"description": "same", "verdict": "supported"}
    path = tmp_path / "reply.json"
    path.write_text(json.dumps(reply), encoding="utf-8")
    assert alder(monkeypatch, path, "--json") == 3
    results = json.loads(capsys.readouterr().out)["results"]
    assert {r["number"] for r in results if r["status"] == "cant_prove"} == {
        "$101.7 million",
        "$41.5 million",
        "$310.0 million",
    }


# --- requests and replies in files --------------------------------------------


def test_save_the_request_then_read_the_reply(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "memo.md").write_text("Revenue was $431.0 million.", encoding="utf-8")
    base = ["check", "memo.md", "--source", "income.csv"]
    assert cli.main([*base, "--save-request", "request.json"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "wrote 1 request to request.json. Nothing was sent." in captured.err
    request = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    assert set(request) == {"model", "max_tokens", "system", "messages", "output_config"}

    answer = json.dumps({"figures": [entry(1, "$431.0 million", "A1.3")]})
    from_api = {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": answer}]}
    for text in (
        answer,
        f"[{answer}]",
        f"```json\n{answer}\n```\n",
        json.dumps(from_api),
        "\ufeff" + answer,
    ):
        (folder / "reply.json").write_text(text, encoding="utf-8")
        assert cli.main([*base, "--reply", "reply.json"]) == 0, text


def test_the_saved_request_is_what_would_be_sent(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeClient(json.dumps({"figures": [entry(1, "$431.0 million", "A1.3")]}))

    def fake(model: str, effort: str, cache_dir: Path | None, max_cost: float | None) -> LLM:
        return LLM(model, effort, None, client, max_cost)

    monkeypatch.setattr(cli, "LLM", fake)
    (folder / "memo.md").write_text("Revenue was $431.0 million.", encoding="utf-8")
    base = ["check", "memo.md", "--source", "income.csv"]
    assert cli.main([*base, "--save-request", "request.json"]) == 0
    assert cli.main(base) == 0
    captured = capsys.readouterr()
    assert client.requests == [json.loads((folder / "request.json").read_text(encoding="utf-8"))]
    assert "Sending memo.md, income.csv to the Claude API." in captured.err
    assert captured.out.endswith("Cost: $0.0002.\n")


@pytest.mark.parametrize("text", ["", "not json", "{", "[" * 100_000, '{"content": [{}]}'])
def test_a_reply_file_that_is_not_json(
    folder: Path, text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "memo.md").write_text("Revenue was $431.0 million.", encoding="utf-8")
    (folder / "reply.json").write_text(text, encoding="utf-8")
    assert cli.main(["check", "memo.md", "--source", "income.csv", "--reply", "reply.json"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "reply.json is not valid JSON" in captured.err


# --- errors -------------------------------------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["memo.md"],
        ["--source", "income.csv"],
        ["--example", "memo.md"],
        ["--example", "--source", "income.csv"],
        ["memo.md", "--source", "income.csv", "--units", "lakhs"],
        ["memo.md", "--source", "income.csv", "--max-cost", "nan"],
        ["memo.md", "--source", "income.csv", "--max-cost", "0"],
        ["memo.md", "--source", "income.csv", "--reply", "a", "--save-request", "b"],
    ],
)
def test_bad_arguments(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["check", *arguments])
    assert stopped.value.code == 2


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["memo.pdf", "--source", "income.csv"], "must be one of .txt, .md, .docx"),
        (["memo.md", "--source", "income.pdf"], "must be one of .csv, .xlsx, .xlsm, .txt, .md"),
        (["missing.md", "--source", "income.csv"], "missing.md"),
        (["memo.md", "--source", "missing.csv"], "missing.csv"),
        (["memo.md", "--source", "a=income.csv", "--source", "a=income.csv"], "NAME=FILE"),
        (["memo.md", "--source", "income.csv", "--model", "other"], "no known price"),
    ],
)
def test_a_check_that_cannot_finish(
    folder: Path, arguments: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "memo.md").write_text("Revenue was $431.0 million.", encoding="utf-8")
    assert cli.main(["check", *arguments]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err


def test_no_key(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_key(**_: object) -> None:
        raise TypeError("Could not resolve authentication method")

    client = FakeClient()
    client.messages.create = no_key
    monkeypatch.setattr(cli, "LLM", lambda *args, **named: LLM(client=client, cache_dir=None))
    (folder / "memo.md").write_text("Revenue was $431.0 million.", encoding="utf-8")
    assert cli.main(["check", "memo.md", "--source", "income.csv"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "ant auth login" in captured.err
