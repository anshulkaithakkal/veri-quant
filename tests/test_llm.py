import os
from pathlib import Path

import anthropic
import pytest

from fakes import FakeClient
from veriquant.llm import LLM, CredentialsError

SCHEMA = {"type": "object"}


def test_reply_is_parsed_and_counted(tmp_path: Path) -> None:
    reply = LLM(cache_dir=tmp_path, client=FakeClient('{"x": 1}')).ask("s", "p", SCHEMA)
    assert reply.data == {"x": 1}
    assert (reply.input_tokens, reply.output_tokens) == (1000, 200)


def test_identical_request_is_served_from_disk(tmp_path: Path) -> None:
    client = FakeClient('{"x": 1}')
    first = LLM(cache_dir=tmp_path, client=client).ask("s", "p", SCHEMA)
    second = LLM(cache_dir=tmp_path, client=client).ask("s", "p", SCHEMA)
    assert first == second
    assert len(client.requests) == 1


@pytest.mark.parametrize(
    "change", [{"model": "other"}, {"effort": "low"}, {"system": "t"}, {"prompt": "q"}]
)
def test_any_change_to_the_request_misses_the_cache(tmp_path: Path, change: dict) -> None:
    client = FakeClient("{}", "{}")
    for options in ({}, change):
        settings = {"model": "m", "effort": "high", "system": "s", "prompt": "p"} | options
        llm = LLM(settings["model"], settings["effort"], tmp_path, client)
        llm.ask(settings["system"], settings["prompt"], SCHEMA)
    assert len(client.requests) == 2


@pytest.mark.parametrize(
    ("text", "stop_reason"),
    [('{"x": 1}', "refusal"), ('{"x": ', "max_tokens"), ("not json", "end_turn")],
)
def test_unusable_reply_has_no_data(tmp_path: Path, text: str, stop_reason: str) -> None:
    client = FakeClient(text, stop_reason=stop_reason)
    assert LLM(cache_dir=tmp_path, client=client).ask("s", "p", SCHEMA).data is None


def test_missing_credentials_are_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [name for name in os.environ if name.startswith("ANTHROPIC_")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr("veriquant.llm.api_key", lambda: None)
    monkeypatch.setattr(anthropic.Anthropic, "_validate_headers", _no_credentials)
    with pytest.raises(CredentialsError, match="ANTHROPIC_API_KEY"):
        LLM(cache_dir=None).ask("s", "p", SCHEMA)


def _no_credentials(*_: object) -> None:
    raise TypeError("Could not resolve authentication method.")
