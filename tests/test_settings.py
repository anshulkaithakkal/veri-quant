from pathlib import Path

import pytest

from veriquant import settings


@pytest.fixture
def folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Path]:
    """An empty working directory and an empty home folder, with no key in the environment."""
    work, home = tmp_path / "work", tmp_path / "home"
    work.mkdir()
    home.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(settings, "HOME", home)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    return work, home


def test_no_key_anywhere(folders: tuple[Path, Path]) -> None:
    assert settings.api_key() is None


@pytest.mark.parametrize(
    "text",
    [
        "ANTHROPIC_API_KEY=k",
        "\ufeffANTHROPIC_API_KEY = 'k'\r\n",
        '# comment\nOTHER=x\nexport ANTHROPIC_API_KEY="k"\n',
    ],
)
def test_key_from_the_home_folder(folders: tuple[Path, Path], text: str) -> None:
    (folders[1] / ".env").write_text(text, encoding="utf-8")
    assert settings.api_key() == "k"


def test_working_directory_wins_unless_its_key_is_empty(folders: tuple[Path, Path]) -> None:
    work, home = folders
    (home / ".env").write_text("ANTHROPIC_API_KEY=home", encoding="utf-8")
    (work / ".env").write_text("ANTHROPIC_API_KEY=work", encoding="utf-8")
    assert settings.api_key() == "work"
    (work / ".env").write_text("ANTHROPIC_API_KEY=", encoding="utf-8")
    assert settings.api_key() == "home"


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"])
def test_environment_wins(
    folders: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    (folders[0] / ".env").write_text("ANTHROPIC_API_KEY=file", encoding="utf-8")
    monkeypatch.setenv(name, "environment")
    assert settings.api_key() is None  # the SDK reads the environment itself
