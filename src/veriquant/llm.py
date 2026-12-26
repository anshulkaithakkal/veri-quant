"""Claude client with structured output and a disk cache.

Replies are cached under a hash of the full request, so changing the model, the
effort or a single character of a prompt is a miss, and rerunning an evaluation
costs nothing.
"""

import hashlib
import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import anthropic

from veriquant.settings import HOME, api_key

MODEL = "claude-haiku-5-5"
EFFORT = "medium"
MAX_TOKENS = 8000  # includes the model's thinking
CACHE_DIR = HOME / "cache"


@dataclass(frozen=True)
class Price:
    """USD per million tokens."""

    input: float
    output: float
    cache_read: float

    def cost(self, reply: "Reply") -> float:
        return (
            reply.input_tokens * self.input
            # Writing the 5-minute prompt cache costs a quarter more than plain input.
            + reply.cache_write_tokens * self.input * 1.25
            + reply.cache_read_tokens * self.cache_read
            + reply.output_tokens * self.output
        ) / 1e6


# https://platform.claude.com/docs/en/about-claude/pricing, read on 2026-12-26
PRICES = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01),
    "claude-sonnet-5-6": Price(2.00, 10.00, 0.10),
    "claude-opus-5-6": Price(4.00, 20.00, 0.20),
}
LONG_PROMPT = 100_000
LONG_PROMPT_PRICES = {"claude-haiku-5-5": Price(0.50, 2.50, 0.05)}


class UnavailableError(ValueError):
    """The API gave no usable answer, through no fault of the request."""


class CredentialsError(UnavailableError):
    """The Anthropic SDK found no API key or sign-in."""


class CostLimitError(ValueError):
    """The next call could cost more than what is left of the limit."""


@dataclass(frozen=True)
class Reply:
    data: dict[str, Any] | None  # None if the model refused or was cut off
    stop_reason: str
    input_tokens: int
    output_tokens: int
    # Tokens in and out of Anthropic's prompt cache. `input_tokens` does not include them.
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        return self.input_tokens + self.cache_write_tokens + self.cache_read_tokens


def cost_of(model: str, reply: Reply) -> float | None:
    """The price of one reply in USD, or None for a model with no known price."""
    if reply.prompt_tokens > LONG_PROMPT and model in LONG_PROMPT_PRICES:
        return LONG_PROMPT_PRICES[model].cost(reply)
    return PRICES[model].cost(reply) if model in PRICES else None


class LLM:
    def __init__(
        self,
        model: str = MODEL,
        effort: str = EFFORT,
        cache_dir: Path | None = CACHE_DIR,
        client: Any = None,
        max_cost: float | None = None,
    ) -> None:
        if max_cost is not None and model not in PRICES:
            raise ValueError(f"no known price for {model}, so its cost cannot be limited")
        self.model = model
        self.effort = effort
        self.cache_dir = cache_dir
        self._client = client
        self.max_cost = max_cost
        self._changed = threading.Condition()
        self._reserved = 0.0
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_write_tokens = 0
        self.cache_read_tokens = 0
        self.calls = 0  # new ones only, like `new_cost`
        self._cost = 0.0
        self._new_cost = 0.0

    @property
    def client(self) -> Any:
        # Created on first use, so a fully cached run needs no credentials.
        if self._client is None:
            self._client = anthropic.Anthropic(api_key=api_key(), max_retries=5)
        return self._client

    def request(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        shared: str = "",
        cache: bool = False,
        max_tokens: int = MAX_TOKENS,
    ) -> dict[str, Any]:
        """The body of one API call.

        `shared` goes in front of the prompt. With `cache`, calls that share it within five
        minutes read it from Anthropic's prompt cache.
        """
        content: str | list[dict[str, Any]] = prompt
        if shared:
            first: dict[str, Any] = {"type": "text", "text": shared}
            if cache:
                first["cache_control"] = {"type": "ephemeral"}
            content = [first, {"type": "text", "text": prompt}]
        return {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": content}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }

    def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
        """Send one prompt and return a reply matching the JSON schema."""
        return self.send(self.request(system, prompt, schema))

    def send(self, request: dict[str, Any]) -> Reply:
        path = self._cache_path(request)
        if path and path.exists():
            return self._count(Reply(**json.loads(path.read_text(encoding="utf-8"))))

        with self._reserve(request):
            # Counted first: the call is paid for even if saving the reply fails.
            reply = self._count(self._send(request), new=True)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
                tmp.write_text(json.dumps(asdict(reply)), encoding="utf-8")
                os.replace(tmp, path)
            return reply

    @property
    def cost(self) -> float | None:
        """Price in USD of every reply so far, as if none had been saved."""
        return self._cost if self.model in PRICES else None

    @property
    def new_cost(self) -> float | None:
        """Price in USD of the calls this object made. Saved replies are free."""
        return self._new_cost if self.model in PRICES else None

    def _send(self, request: dict[str, Any]) -> Reply:
        try:
            return _parse(self.client.messages.create(**request))
        except anthropic.AuthenticationError as error:
            raise CredentialsError(
                "the API key was refused (401): create a new one at platform.claude.com and put "
                f"ANTHROPIC_API_KEY=... in {HOME / '.env'}"
            ) from error
        except anthropic.APIConnectionError as error:
            raise UnavailableError(
                "cannot reach the Claude API: check the internet connection and try again"
            ) from error
        except (
            AttributeError,
            json.JSONDecodeError,
            anthropic.APIResponseValidationError,
        ) as error:
            raise UnavailableError(
                "the API sent an answer that is not a Claude reply: try again"
            ) from error
        except TypeError as error:  # what the SDK raises when it finds no credentials
            if "authentication" not in str(error):
                raise
            raise CredentialsError(
                "no Claude credentials: run `ant auth login`, or put "
                f"ANTHROPIC_API_KEY=... in {HOME / '.env'}"
            ) from error

    @contextmanager
    def _reserve(self, request: dict[str, Any]) -> Iterator[None]:
        """Set aside the most this call can cost, so that calls in parallel stay in the limit.

        Waits while other calls might still give some of their share back.
        """
        if self.max_cost is None:
            yield
            return
        worst = self._worst_cost(request)
        with self._changed:
            while self._new_cost + self._reserved + worst > self.max_cost:
                if not self._reserved:
                    raise CostLimitError(
                        f"cost limit reached: ${self._new_cost:.4f} of ${self.max_cost:.2f} is "
                        f"spent and the next call could cost ${worst:.4f}"
                    )
                self._changed.wait()
            self._reserved += worst
        try:
            yield
        finally:
            with self._changed:
                self._reserved -= worst
                if self._reserved < 1e-12:  # what floating point leaves behind
                    self._reserved = 0.0
                self._changed.notify_all()

    def _worst_cost(self, request: dict[str, Any]) -> float:
        # A token is at least one byte, and all of the prompt could be written to the cache.
        size = len(json.dumps(request, ensure_ascii=False).encode())
        cost = cost_of(self.model, Reply(None, "", 0, request["max_tokens"], size))
        assert cost is not None  # __init__ refuses a limit without a price
        return cost

    def _count(self, reply: Reply, new: bool = False) -> Reply:
        cost = cost_of(self.model, reply) or 0.0
        with self._changed:
            self.input_tokens += reply.input_tokens
            self.output_tokens += reply.output_tokens
            self.cache_write_tokens += reply.cache_write_tokens
            self.cache_read_tokens += reply.cache_read_tokens
            self._cost += cost
            if new:
                self.calls += 1
                self._new_cost += cost
        return reply

    def _cache_path(self, request: dict[str, Any]) -> Path | None:
        if self.cache_dir is None:
            return None
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        return self.cache_dir / key[:2] / f"{key}.json"


def _parse(response: Any) -> Reply:
    data = None
    # Any other stop reason (refusal, max_tokens, ...) may leave partial JSON behind.
    if response.stop_reason == "end_turn":
        text = "".join(block.text for block in response.content if block.type == "text")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = None
    return Reply(
        data=data,
        stop_reason=response.stop_reason,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        cache_write_tokens=getattr(response.usage, "cache_creation_input_tokens", None) or 0,
        cache_read_tokens=getattr(response.usage, "cache_read_input_tokens", None) or 0,
    )
