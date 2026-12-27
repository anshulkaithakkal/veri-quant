"""The Claude Code plugin must fit the version of the command it calls."""

import json
import re
import tomllib
from pathlib import Path

import pytest

from veriquant.cli import build_parser

ROOT = Path(__file__).parents[1]
SKILL = (ROOT / "plugin/skills/check-numbers/SKILL.md").read_text(encoding="utf-8")


def test_the_plugin_has_the_version_of_the_package() -> None:
    plugin = json.loads((ROOT / "plugin/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert plugin["version"] == package["project"]["version"]
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    (entry,) = market["plugins"]
    assert entry["name"] == plugin["name"]
    assert (ROOT / entry["source"] / ".claude-plugin").is_dir()


def test_the_commands_in_the_skill_exist() -> None:
    lines = [line.split() for line in SKILL.splitlines() if line.startswith("   veriquant ")]
    assert len(lines) == 3
    prepare, finish, again = (build_parser().parse_args(words[1:]) for words in lines)
    assert prepare.prepare == finish.finish == again.again == Path("veriquant-check-1")
    assert prepare.memo == Path("report.md")
    assert prepare.source == ["accounts.xlsx", "notes.txt"]


def test_only_the_steps_without_an_api_call_are_allowed_in_advance() -> None:
    (allowed,) = [line for line in SKILL.splitlines() if line.startswith("allowed-tools:")]
    steps = ("--prepare", "--finish", "--again")
    assert allowed.count("(") == 6
    assert all(allowed.count(f"(veriquant check {step} *)") == 2 for step in steps)


def test_every_install_line_names_the_package_on_pypi() -> None:
    from veriquant.mcp_server import INSTALL

    files = ["README.md", "docs/check.md", "plugin/skills/check-numbers/SKILL.md"]
    texts = [(ROOT / name).read_text(encoding="utf-8") for name in files]
    assert not any("git+https" in text for text in (*texts, INSTALL))
    assert "uv tool install veriquant" in texts[0] and "pip install veriquant" in texts[0]
    assert "uv tool install --upgrade veriquant" in texts[2]


def test_the_readme_has_no_relative_links() -> None:
    """They would not work on its PyPI page."""
    links = re.findall(r"\]\(([^)]+)\)", (ROOT / "README.md").read_text(encoding="utf-8"))
    assert links and all(link.startswith("https://") for link in links)


def test_the_links_in_the_docs_lead_somewhere() -> None:
    repo = "https://github.com/anshulkaithakkal/veri-quant/"
    for name in ("README.md", "docs/check.md", "docs/question-answering.md"):
        for link in re.findall(r"\]\(([^)]+)\)", (ROOT / name).read_text(encoding="utf-8")):
            path, _, anchor = link.partition("#")
            if local := re.match(re.escape(repo) + "(?:blob|raw|tree)/main/(.+)", path):
                target = ROOT / local[1]
            elif "://" in path:
                continue
            else:
                target = (ROOT / name).parent / path
            assert target.exists(), link
            if anchor:
                headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
                slugs = [re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings]
                assert anchor in slugs, link


OLDER = ("data", "ask", "eval", "score", "claims", "load", "index", "recall", "serve")


def test_the_help_lists_only_what_most_people_need(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--help"])
    listed = re.findall(r"^    (\w+) ", capsys.readouterr().out, re.M)
    assert listed == ["check", "mcp"]


@pytest.mark.parametrize("name", OLDER)
def test_the_older_commands_still_work(name: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        build_parser().parse_args([name, "--help"])
    assert stopped.value.code == 0
    assert f"usage: veriquant {name}" in capsys.readouterr().out
    assert f"`veriquant {name}`" in (ROOT / "docs/question-answering.md").read_text(
        encoding="utf-8"
    )


def test_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        build_parser().parse_args(["--version"])
    assert stopped.value.code == 0
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert capsys.readouterr().out == f"veriquant {package['version']}\n"
