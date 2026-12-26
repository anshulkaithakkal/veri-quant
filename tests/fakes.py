from types import SimpleNamespace
from typing import Any


class FakeClient:
    """Stands in for anthropic.Anthropic: replays canned replies, records requests."""

    def __init__(self, *texts: str, stop_reason: str = "end_turn", **usage: int | None) -> None:
        self.texts = list(texts)
        self.stop_reason = stop_reason
        self.usage = {"input_tokens": 1000, "output_tokens": 200} | usage
        self.requests: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **request: Any) -> SimpleNamespace:
        self.requests.append(request)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=self.texts.pop(0)),
            ],
            usage=SimpleNamespace(**self.usage),
        )
