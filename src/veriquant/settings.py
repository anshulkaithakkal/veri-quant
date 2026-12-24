"""Where VeriQuant keeps its files, and where it looks for an API key."""

import os
from pathlib import Path

# One folder per user, so the command works from any directory.
HOME = Path(os.environ.get("VERIQUANT_HOME") or Path.home() / ".veriquant")


def api_key() -> str | None:
    """The key from ./.env or HOME/.env, or None to let the Anthropic SDK find credentials."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return None
    for path in (Path(".env"), HOME / ".env"):
        if not path.is_file():
            continue
        # utf-8-sig: Notepad and older PowerShell versions may add a byte order mark.
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.strip().removeprefix("export ").partition("=")
            value = value.strip().strip("\"'")
            if name.strip() == "ANTHROPIC_API_KEY" and value:
                return value
    return None
