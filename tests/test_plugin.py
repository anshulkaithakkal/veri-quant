"""The Claude Code plugin must fit the version of the command it calls."""

import json
import tomllib
from pathlib import Path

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
