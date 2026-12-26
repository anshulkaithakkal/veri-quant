import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest

from fakes import FakeClient
from veriquant.llm import LLM, CostLimitError, CredentialsError, Reply, cost_of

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


_REFUSED = SimpleNamespace(status_code=401, headers={}, request=None)


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (anthropic.AuthenticationError("no", response=_REFUSED, body=None), "refused .401.*create"),
        (anthropic.APIConnectionError(request=None), "check the internet connection"),
        (json.JSONDecodeError("Expecting value", "<html>", 0), "not a Claude reply"),
        ("<html>a login page</html>", "not a Claude reply"),
    ],
)
def test_a_failed_call_says_what_to_do(failure: Exception | str, message: str) -> None:
    """The command line prints a ValueError as one line; anything else would be a traceback."""

    def create(**_: object) -> str:
        if isinstance(failure, Exception):
            raise failure
        return failure

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    with pytest.raises((ValueError, CredentialsError), match=message):
        LLM(cache_dir=None, client=client).ask("s", "p", SCHEMA)


# --- cost ---------------------------------------------------------------------

HAIKU = "claude-haiku-5-5"


@pytest.mark.parametrize(
    ("model", "reply", "expected"),
    [
        (HAIKU, Reply({}, "", 1000, 200), 0.0002),
        # 1000 plain, 10,000 written at 1.25x, 50,000 read at 0.1x
        (HAIKU, Reply({}, "", 1000, 0, 10_000, 50_000), 0.0001 + 0.00125 + 0.0005),
        # Over 100,000 tokens every price is five times higher, and cached tokens count.
        (HAIKU, Reply({}, "", 100_000, 0), 0.01),
        (HAIKU, Reply({}, "", 1, 0, 0, 100_000), 0.0000005 + 0.005),
        ("claude-sonnet-5-6", Reply({}, "", 0, 0, 0, 1_000_000), 0.10),
        ("unknown", Reply({}, "", 1000, 200), None),
    ],
)
def test_cost_of_a_reply(model: str, reply: Reply, expected: float | None) -> None:
    assert cost_of(model, reply) == (expected and pytest.approx(expected))


def test_cached_tokens_are_read_from_the_usage(tmp_path: Path) -> None:
    client = FakeClient("{}", cache_creation_input_tokens=30, cache_read_input_tokens=None)
    llm = LLM(cache_dir=tmp_path, client=client)
    assert llm.ask("s", "p", SCHEMA).cache_write_tokens == llm.cache_write_tokens == 30
    assert llm.cache_read_tokens == 0


def test_replies_saved_by_older_versions_still_load(tmp_path: Path) -> None:
    llm = LLM(cache_dir=tmp_path, client=FakeClient("{}"))
    llm.ask("s", "p", SCHEMA)
    (saved,) = tmp_path.rglob("*.json")
    old = {"data": {"x": 1}, "stop_reason": "end_turn", "input_tokens": 5, "output_tokens": 6}
    saved.write_text(json.dumps(old), encoding="utf-8")
    assert LLM(cache_dir=tmp_path, client=object()).ask("s", "p", SCHEMA) == Reply(**old)


def test_saved_replies_cost_nothing_new(tmp_path: Path) -> None:
    LLM(cache_dir=tmp_path, client=FakeClient("{}")).ask("s", "p", SCHEMA)
    llm = LLM(cache_dir=tmp_path, client=FakeClient("{}"), max_cost=0.01)
    llm.ask("s", "p", SCHEMA)
    assert (llm.calls, llm.new_cost, llm.cost) == (0, 0, pytest.approx(0.0002))
    llm.ask("s", "q", SCHEMA)
    assert (llm.calls, llm.new_cost, llm.cost) == (
        1,
        pytest.approx(0.0002),
        pytest.approx(0.0004),
    )


def test_the_limit_stops_new_calls_but_not_saved_replies(tmp_path: Path) -> None:
    LLM(cache_dir=tmp_path, client=FakeClient("{}")).ask("s", "saved", SCHEMA)
    client = FakeClient("{}")
    llm = LLM(cache_dir=tmp_path, client=client, max_cost=0)
    assert llm.ask("s", "saved", SCHEMA).data == {}
    with pytest.raises(CostLimitError, match="cost limit reached"):
        llm.ask("s", "new", SCHEMA)
    assert client.requests == []


def test_a_limit_needs_a_known_price() -> None:
    with pytest.raises(ValueError, match="no known price for mystery"):
        LLM("mystery", max_cost=1.0)


def test_parallel_calls_stay_within_the_limit() -> None:
    client = FakeClient(*["{}"] * 50, output_tokens=8000)  # every reply costs the maximum
    create, running, most = client.messages.create, 0, 0
    lock = threading.Lock()

    def slow(**request: object) -> object:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.005)
        with lock:
            running -= 1
            return create(**request)

    client.messages.create = slow
    llm = LLM(cache_dir=None, client=client, max_cost=0.05)

    def ask(n: int) -> bool:
        try:
            llm.ask("s", str(n), SCHEMA)
        except CostLimitError:
            return False
        return True

    with ThreadPoolExecutor(16) as pool:
        done = list(pool.map(ask, range(50)))
    assert llm.new_cost <= 0.05
    assert llm.calls == sum(done) == 12  # 12 x $0.0041 fit, 13 do not
    assert most > 1


def test_a_failed_call_gives_its_share_back() -> None:
    class Broken:
        class messages:
            @staticmethod
            def create(**_: object) -> None:
                raise ConnectionError("no network")

    llm = LLM(cache_dir=None, client=Broken(), max_cost=0.005)
    for _ in range(3):  # a leaked share would raise CostLimitError on the second call
        with pytest.raises(ConnectionError):
            llm.ask("s", "p", SCHEMA)
    assert llm.new_cost == 0
