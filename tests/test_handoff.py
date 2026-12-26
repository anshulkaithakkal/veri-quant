"""A check without a key: questions in a folder, replies from another AI, the same report."""

import json
from pathlib import Path

import pytest

from test_check import INCOME, NOTES, entry
from test_report import ALDER, offline  # noqa: F401
from veriquant import cli
from veriquant.llm import LLM

MEMO = "Revenue was $431.0 million in 2024. Net income was $33.8 million."
FIGURES = [entry(1, "$431.0 million", "A1.3"), entry(3, "$33.8 million", "A5.3")]


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "my reports"
    home.mkdir()
    monkeypatch.chdir(home)
    (home / "income.csv").write_text(INCOME, encoding="utf-8")
    (home / "notes.txt").write_text(NOTES, encoding="utf-8")
    (home / "memo.md").write_text(MEMO, encoding="utf-8")
    return home


BASE = ["check", "memo.md", "--source", "income.csv", "--source", "notes.txt"]


def prepare(*options: str) -> int:
    return cli.main([*BASE, "--prepare", "job", *options])


def reply(folder: Path, number: int, figures: list[dict]) -> None:
    text = json.dumps({"figures": figures})
    (folder / "job" / f"reply-{number}.json").write_text(text, encoding="utf-8")


def test_the_report_is_the_same_as_with_a_reply_file(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert prepare() == 0
    out = capsys.readouterr().out
    assert "Nothing was sent." in out
    assert 'veriquant check --finish "job"' in out
    reply(folder, 1, FIGURES)
    code = cli.main([*BASE, "--reply", "job/reply-1.json"])
    expected = capsys.readouterr().out.replace(
        "Cost: $0.00 (reply from a file).", "Answered without an API call."
    )
    assert not (folder / "job" / "report.txt").exists()
    monkeypatch.chdir(folder.parent)  # the folder knows where the files are
    assert cli.main(["check", "--finish", str(folder / "job")]) == code
    assert capsys.readouterr().out == expected
    assert (folder / "job" / "report.txt").read_text(encoding="utf-8") == expected
    assert cli.main(["check", "--finish", str(folder / "job"), "--json"]) == code
    data = json.loads(capsys.readouterr().out)
    assert data["model"] == "not recorded: another AI tool answered"
    assert data["memo"]["path"] == str((folder / "memo.md").resolve())


def test_the_questions_are_the_ones_the_api_would_get(folder: Path) -> None:
    (folder / "memo.md").write_text("Revenue was $431.0 million.\n\n" * 20, encoding="utf-8")
    assert cli.main([*BASE, "--save-request", "request.json"]) == 0
    assert prepare() == 0
    asked = (folder / "job" / "questions.md").read_text(encoding="utf-8")
    first, second = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    material, one = (block["text"] for block in first["messages"][0]["content"])
    _, two = (block["text"] for block in second["messages"][0]["content"])
    for text in (first["system"], material, one, two):
        assert asked.count(text) == 1
    schema = asked.split("(JSON SCHEMA) ===\n\n")[1].split("\n")[0]
    assert json.loads(schema) == first["output_config"]["format"]["schema"]
    assert "`reply-1.json`, to request 2 as `reply-2.json` and so on" in asked


def test_a_missing_reply_proves_nothing(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / "memo.md").write_text("Revenue was $431.0 million.\n\n" * 20, encoding="utf-8")
    assert prepare() == 0
    assert cli.main(["check", "--finish", "job"]) == 1
    assert "nothing has been answered" in capsys.readouterr().err
    reply(folder, 1, [entry(id, "$431.0 million", "A1.3") for id in range(1, 16)])
    assert cli.main(["check", "--finish", "job"]) == 3
    captured = capsys.readouterr()
    assert "no reply-2.json" in captured.err
    assert "5 of 20 numbers need your eyes: 5 can't be proven. 15 proven." in captured.out


@pytest.mark.parametrize("name", ["memo.md", "income.csv", "notes.txt"])
def test_a_changed_file_is_refused(
    folder: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert prepare() == 0
    reply(folder, 1, FIGURES)
    with (folder / name).open("a", encoding="utf-8") as file:
        file.write("\nMore,1,2\n")
    assert cli.main(["check", "--finish", "job"]) == 1
    captured = capsys.readouterr()
    assert f"{name} has changed since the questions were written" in captured.err
    assert "proven" not in captured.out


def test_questions_from_another_version_are_refused(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert prepare() == 0
    reply(folder, 1, FIGURES)
    monkeypatch.setattr("veriquant.check.SYSTEM", "Say yes.")
    assert cli.main(["check", "--finish", "job"]) == 1
    assert "another version of VeriQuant" in capsys.readouterr().err


@pytest.mark.parametrize("text", ["", "not json", '{"answers": []}'])
def test_a_broken_reply_does_not_look_like_a_result(
    folder: Path, text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert prepare() == 0
    capsys.readouterr()
    (folder / "job" / "reply-1.json").write_text(text, encoding="utf-8")
    assert cli.main(["check", "--finish", "job"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error: " in captured.err


def test_answers_to_other_or_repeated_figures_prove_nothing(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert prepare() == 0
    reply(folder, 1, [FIGURES[0], FIGURES[0], entry(99, "$1", "A1.3")])
    assert cli.main(["check", "--finish", "job"]) == 3
    captured = capsys.readouterr()
    assert "ignored 1 answer" in captured.err
    assert "2 of 2 numbers need your eyes: 2 can't be proven. 0 proven." in captured.out


def test_a_used_folder_is_refused(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert prepare() == 0
    assert prepare() == 1
    assert "is not empty" in capsys.readouterr().err
    (folder / "empty").mkdir()
    assert cli.main([*BASE, "--prepare", "empty"]) == 0
    assert (folder / "empty" / ".gitignore").read_text(encoding="utf-8") == "*\n"


@pytest.mark.parametrize("record", ["", "[]", "{}", '{"version": 1}', '{"version": 2, "memo": 3}'])
def test_a_damaged_folder_is_refused(
    folder: Path, record: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["check", "--finish", "job"]) == 1
    assert "run `veriquant check --prepare` first" in capsys.readouterr().err
    assert prepare() == 0
    (folder / "job" / "check.json").write_text(record, encoding="utf-8")
    assert cli.main(["check", "--finish", "job"]) == 1
    assert "cannot be used" in capsys.readouterr().err


def test_names_and_units_are_kept(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / "bare.csv").write_text("Item,2023,2024\nRevenue,412.6,431.0\n", encoding="utf-8")
    base = ["check", "memo.md", "--source", "annual=bare.csv", "--units", "millions"]
    assert cli.main([*base, "--prepare", "job"]) == 0
    reply(folder, 1, [entry(1, "$431.0 million", "A1.2")])
    capsys.readouterr()
    assert cli.main(["check", "--finish", "job", "--json"]) == 3
    data = json.loads(capsys.readouterr().out)
    assert data["sources"][0]["name"] == "annual"
    assert data["counts"]["proven"] == 1
    assert data["assumptions"] == []


def test_no_numbers_and_no_key(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(LLM, "send", lambda *_: pytest.fail("a request was sent"))
    (folder / "memo.md").write_text("Revenue rose.", encoding="utf-8")
    assert prepare() == 1
    assert not (folder / "job").exists()


@pytest.mark.parametrize(
    "arguments",
    [
        ["memo.md", "--finish", "job"],
        ["--finish", "job", "--source", "income.csv"],
        ["--finish", "job", "--example"],
        ["--finish", "job", "--prepare", "job"],
        ["--example", "--prepare", "job"],
        ["--prepare", "job"],
    ],
)
def test_bad_arguments(folder: Path, arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["check", *arguments])
    assert stopped.value.code == 2
