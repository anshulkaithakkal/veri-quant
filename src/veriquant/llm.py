"""Claude client with structured output and a disk cache.

Replies are cached under a hash of the full request, so changing the model, the
effort or a single character of a prompt is a miss, and rerunning an evaluation
costs nothing.
"""

import hashlib
import json
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import anthropic

from veriquant.settings import HOME, api_key

MODEL = "claude-haiku-5-5"
EFFORT = "medium"
MAX_TOKENS = 8000  # includes the model's thinking
CACHE_DIR = HOME / "cache"
PRICES = {"claude-haiku-5-5": (0.10, 0.50)}  # USD per million input / output tokens


class CredentialsError(ValueError):
    """The Anthropic SDK found no API key or sign-in."""


@dataclass(frozen=True)
class Reply:
    data: dict[str, Any] | None  # None if the model refused or was cut off
    stop_reason: str
    input_tokens: int
    output_tokens: int


class LLM:
    def __init__(
        self,
        model: str = MODEL,
        effort: str = EFFORT,
        cache_dir: Path | None = CACHE_DIR,
        client: Any = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.cache_dir = cache_dir
        self._client = client
        self._lock = threading.Lock()
        self.input_tokens = 0
        self.output_tokens = 0

    @property
    def client(self) -> Any:
        # Created on first use, so a fully cached run needs no credentials.
        if self._client is None:
            self._client = anthropic.Anthropic(api_key=api_key(), max_retries=5)
        return self._client

    def ask(self, system: str, prompt: str, schema: dict[str, Any]) -> Reply:
        """Send one prompt and return a reply matching the JSON schema."""
        request = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }
        path = self._cache_path(request)
        if path and path.exists():
            return self._count(Reply(**json.loads(path.read_text(encoding="utf-8"))))

        try:
            response = self.client.messages.create(**request)
        except TypeError as error:  # what the SDK raises when it finds no credentials
            if "authentication" not in str(error):
                raise
            raise CredentialsError(
                "no Claude credentials: run `ant auth login`, or put "
                f"ANTHROPIC_API_KEY=... in {HOME / '.env'}"
            ) from error
        reply = _parse(response)
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(asdict(reply)), encoding="utf-8")
            os.replace(tmp, path)
        return self._count(reply)

    @property
    def cost(self) -> float | None:
        """Price in USD of every reply so far, as if none had been cached."""
        if self.model not in PRICES:
            return None
        input_price, output_price = PRICES[self.model]
        return (self.input_tokens * input_price + self.output_tokens * output_price) / 1e6

    def _count(self, reply: Reply) -> Reply:
        with self._lock:
            self.input_tokens += reply.input_tokens
            self.output_tokens += reply.output_tokens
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
    )
