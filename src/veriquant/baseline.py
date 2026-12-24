"""The comparison system: the same model answers directly, arithmetic included."""

from typing import Any

from veriquant.data import Example
from veriquant.dsl import Value
from veriquant.generate import render
from veriquant.llm import LLM

SYSTEM = """\
You answer questions about financial reports.

Reply with a kind and a value:
- number: value is the answer, in the unit the question asks for, or in the report's \
unit if it does not say.
- percent: value is the answer in percent, so 12.5 means 12.5%.
- yes or no: value is null.
- unknown: value is null. Use this if the report does not contain what is needed.

Give numbers to at least 4 significant digits."""

SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["number", "percent", "yes", "no", "unknown"]},
        "value": {"type": ["number", "null"]},
    },
    "required": ["kind", "value"],
    "additionalProperties": False,
}


def answer(llm: LLM, example: Example) -> dict[str, Any] | None:
    """Return the model's raw reply, or None if there was no usable one."""
    return llm.ask(SYSTEM, render(example), SCHEMA).data


def to_value(reply: dict[str, Any] | None) -> Value | None:
    """Convert a raw reply to a value; None means the model did not answer."""
    if reply is None or reply["kind"] == "unknown":
        return None
    if reply["kind"] in ("yes", "no"):
        return reply["kind"]
    if reply["value"] is None:
        return None
    return reply["value"] / 100 if reply["kind"] == "percent" else float(reply["value"])
