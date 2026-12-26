"""`veriquant mcp` with a fake model: prints the protocol on stdout like the real one.

Arguments: a file with canned replies (a JSON list of strings) and the cost limit.
"""

import json
import sys
from pathlib import Path

from fakes import FakeClient
from veriquant.llm import LLM
from veriquant.mcp_server import build

if __name__ == "__main__":
    replies = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    client = FakeClient(*replies, input_tokens=90_000)
    build(LLM(cache_dir=None, client=client, max_cost=float(sys.argv[2]))).run("stdio")
