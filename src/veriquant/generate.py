"""Ask the model for a program instead of an answer."""

from veriquant.data import Example
from veriquant.llm import LLM

SYSTEM = """\
You translate questions about financial reports into short programs. A separate \
interpreter runs the program, so do not calculate anything yourself.

A program is a comma-separated list of steps. Each step is op(arg1, arg2).

Arithmetic operations:
  add, subtract, multiply, divide
  exp(a, b)      a to the power b
  greater(a, b)  yes if a > b, otherwise no
Arguments are numbers, #k for the result of step k (counting from 0), or a \
constant: const_1 to const_10, const_100, const_1000 and further powers of ten \
up to const_1000000000, or const_m1 for -1.

Table operations over every value in one row:
  table_sum(row name, none), table_average, table_max, table_min
Copy the row name exactly as it appears in the first column.

Rules:
- Copy numbers as printed in the report or the question, without currency signs or \
thousands separators. Keep a % sign: write 8.75%, not 0.0875. Numbers that appear \
in neither place are rejected.
- Steps cannot be nested. Use #k to refer to an earlier result.
- Leave ratios, percentages and percent changes as fractions. Do not multiply by 100.
- Give the result in the unit the question asks for, or in the report's unit if it \
does not say.
- If the report does not contain what is needed, return null.

Example: "what was the percent change in revenue from 2018 to 2019?" with revenue of \
$ 5,829 in 2019 and $ 5,735 in 2018 gives
subtract(5829, 5735), divide(#0, 5735)"""

SCHEMA = {
    "type": "object",
    "properties": {"program": {"type": ["string", "null"]}},
    "required": ["program"],
    "additionalProperties": False,
}


def render(example: Example) -> str:
    """Lay out a report and its question as plain text."""
    table = "\n".join(" | ".join(row) for row in example.table)
    parts = ["\n".join(example.pre_text), table, "\n".join(example.post_text)]
    report = "\n\n".join(part for part in parts if part)
    return f"<report>\n{report}\n</report>\n\nQuestion: {example.question}"


def generate(llm: LLM, example: Example) -> str | None:
    """Return the model's program, or None if it declined or gave no usable reply."""
    reply = llm.ask(SYSTEM, render(example), SCHEMA)
    return reply.data["program"] if reply.data else None
