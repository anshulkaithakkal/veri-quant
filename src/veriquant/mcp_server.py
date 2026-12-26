"""The check as a tool for AI assistants, over the Model Context Protocol.

The assistant that calls it is not trusted. It names files and cannot type in source data, it
cannot raise the cost limit, and an error can never look like a finished check.
"""

import hashlib
import json
import shlex
import shutil
import sys
import sysconfig
import threading
import traceback
from pathlib import Path
from typing import Annotated, Any, Literal

import anthropic

from veriquant import check, report
from veriquant.library import TEXT_TYPES, parse_spec, read_sources
from veriquant.llm import LLM
from veriquant.source import decode

DESCRIPTION = (
    "Checks every number in a finance memo against source files on this computer. Returns each as "
    "proven, wrong or can't prove, with the source cells or sentences. Use before presenting "
    "figures from a table or a report as fact. Sends the memo and the sources to the Claude API "
    "and costs the user money. Only 'proven' numbers may be called verified."
)
NOT_FINISHED = "The check did not finish. Nothing has been verified."
INSTALL = 'pip install "veriquant[mcp] @ git+https://github.com/anshulkaithakkal/veri-quant"'
# Claude Code moves longer results to a file, where the assistant may not look.
MAX_RESULT = 40_000
_FIRST = ("all_proven", "summary", "rule", "assumptions")
_SHORT = ("id", "status", "line", "number")

Units = Literal["ones", "thousands", "millions", "billions"]


class Checker:
    """Runs checks one at a time. All of them share the cost limit of `llm`."""

    def __init__(self, llm: LLM) -> None:
        self.llm = llm
        self._one_at_a_time = threading.Lock()

    def run(
        self,
        source_paths: list[str],
        memo_path: str | None = None,
        memo_text: str | None = None,
        units: str | None = None,
    ) -> dict[str, Any]:
        """The result as JSON. Raises an error if the check did not finish."""
        if (memo_path is None) == (memo_text is None):
            raise ValueError("give either memo_path or memo_text, not both or neither")
        if not source_paths:
            raise ValueError("give at least one file in source_paths")
        if memo_path is not None:
            path = _full_path(memo_path)
            if path.suffix.lower() not in TEXT_TYPES:
                raise ValueError(f"{path}: a memo must be one of {', '.join(TEXT_TYPES)}")
            data = path.read_bytes()
            memo = decode(data, path)
        else:
            memo = memo_text or ""
            data = memo.encode("utf-8", "replace")
        files = [parse_spec(source) for source in source_paths]
        for file in files:
            _full_path(str(file.path))
        library = read_sources(files, units)
        digest = hashlib.sha256(data).hexdigest()
        check.refuse_memo_as_source(digest, library)

        with self._one_at_a_time:
            before = self.llm.new_cost or 0.0
            done = check.judge(memo, library, check.ask(memo, library, self.llm))
            cost = (self.llm.new_cost or 0.0) - before
        result = report.as_json(done, memo_path, digest, self.llm.model, cost)
        if any(found.code == "cost_limit" for found in done.results):
            result["note"] = (
                f"The user's cost limit of ${self.llm.max_cost:.2f} for this server is reached. "
                "Only the user can raise it, by starting `veriquant mcp` with a higher --max-cost."
            )
        return _arranged(result)


def _full_path(text: str) -> Path:
    path = Path(text)
    # The server runs in a folder that the assistant does not know, so "income.csv" could be
    # some other file with the same name.
    if not path.is_absolute():
        raise ValueError(f"{text}: give the full path of the file")
    return path


def _arranged(result: dict[str, Any]) -> dict[str, Any]:
    """Put what matters first, and shorten proven numbers if the whole is too long to be read."""
    ordered = {name: result[name] for name in (*_FIRST, "note") if name in result}
    ordered |= result
    if len(_as_text(ordered)) > MAX_RESULT:
        ordered["results"] = [
            {name: found[name] for name in _SHORT} | _marks(found)
            if found["status"] == "proven"
            else found
            for found in ordered["results"]
        ]
        ordered["shortened"] = "Proven numbers are listed without their source cells."
    return ordered


def _marks(found: dict[str, Any]) -> dict[str, Any]:
    """What a reader must know about a proven number, however long the result is."""
    return {name: found[name] for name in ("assumes_unit", "note") if found[name]}


def _as_text(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False)


def build(llm: LLM) -> Any:
    """The MCP server. Needs the optional `mcp` package."""
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp_types import CallToolResult, TextContent, ToolAnnotations
        from pydantic import Field
    except ImportError as error:
        raise ValueError(f"the AI tool connection is an optional part: {INSTALL}") from error

    checker = Checker(llm)
    server = MCPServer("veriquant", instructions=report.RULE, log_level="WARNING")

    def check_numbers(
        source_paths: Annotated[
            list[str],
            Field(
                description="Full paths of the sources: .xlsx or .csv tables, .txt or .md text. "
                "For one sheet of a workbook, add # and its name"
            ),
        ],
        memo_path: Annotated[
            str | None, Field(description="Full path of the memo, .md or .txt. Or use memo_text")
        ] = None,
        memo_text: Annotated[
            str | None, Field(description="The memo itself, word for word. Or use memo_path")
        ] = None,
        units: Annotated[
            Units | None,
            Field(description="Only if a source does not state its unit and the user told you it"),
        ] = None,
    ) -> CallToolResult:
        try:
            result = checker.run(source_paths, memo_path, memo_text, units)
        except (ValueError, OSError, anthropic.AnthropicError) as error:
            text = f"{NOT_FINISHED} {error}"
        except Exception:
            traceback.print_exc()  # to stderr, which the client logs
            text = f"{NOT_FINISHED} VeriQuant failed unexpectedly."
        else:
            return CallToolResult(
                content=[TextContent(type="text", text=_as_text(result))], structured_content=result
            )
        return CallToolResult(content=[TextContent(type="text", text=text)], is_error=True)

    server.add_tool(
        check_numbers,
        title="Check numbers",
        description=DESCRIPTION,
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
        structured_output=False,
    )
    return server


def setup_command(options: list[str]) -> str:
    """The line that connects Claude Code, with the full path of this installation's command."""
    found = shutil.which("veriquant", path=sysconfig.get_path("scripts"))
    program = found or str(Path(sys.argv[0]).resolve())
    words = [program, "mcp", *options]
    if sys.platform == "win32":
        # Git Bash would drop the backslashes of a path without quotes.
        quoted = [f'"{word}"' if set(word) & {" ", "\\"} else word for word in words]
    else:
        quoted = [shlex.quote(word) for word in words]
    return "claude mcp add --transport stdio --scope user veriquant -- " + " ".join(quoted)
