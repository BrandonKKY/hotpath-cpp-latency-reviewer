"""Tests for the MCP server: the tools directly, then a real client talking to `python mcp_server.py` over stdio."""

import asyncio
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

import mcp_server  # noqa: E402
from mcp_server import compile_and_bench, lookup_pattern  # noqa: E402

ORIGINAL = ("#include <cstdint>\n#include <vector>\nuint64_t run(const std::vector<uint64_t>& input) {\n"
            "  uint64_t t = 0;\n  for (auto v : input) t += v;\n  return t;\n}\n")


def test_lookup_returns_catalog_text_and_the_knowledge_note():
    """A known id gives its catalog fields and its knowledge/ note."""
    text = lookup_pattern("node_container")
    assert "id: node_container" in text and "# Node-based container" in text


def test_lookup_of_an_unknown_id_lists_the_valid_ones():
    """An unknown id is answered, not raised, with the list to pick from."""
    text = lookup_pattern("nope")
    assert text.startswith("Unknown pattern id 'nope'") and "node_container" in text


@pytest.mark.skipif(shutil.which("g++") is None, reason="needs g++")
def test_compile_and_bench_reports_a_wrong_rewrite():
    """A rewrite that returns 0 FAILs and names the first input that differs."""
    wrong = ORIGINAL.replace("return t;", "return 0;")
    r = asyncio.run(compile_and_bench(ORIGINAL, wrong))
    assert r["verdict"] == "FAIL" and r["first_diff"] == "n=1" and r["rewrite_status"] == "ran"


async def talk_to_server():
    """Start the server as a subprocess, list its tools and call lookup_pattern, as an MCP client would."""
    params = StdioServerParameters(command=sys.executable, args=[os.path.join(ROOT, "mcp_server.py")], cwd=ROOT)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = sorted(t.name for t in (await session.list_tools()).tools)
            reply = await session.call_tool("lookup_pattern", {"pattern_id": "missing_reserve"})
            return tools, reply.content[0].text


def test_a_real_client_sees_both_tools_over_stdio():
    """End to end over MCP's stdio transport: both tools are listed and lookup_pattern answers."""
    tools, text = asyncio.run(asyncio.wait_for(talk_to_server(), timeout=60))
    assert tools == ["compile_and_bench", "lookup_pattern"] and "id: missing_reserve" in text


def test_a_slow_check_does_not_block_other_tool_calls(monkeypatch):
    """While compile_and_bench waits on a 1 s check, lookup_pattern is still answered (and finishes first)."""
    import time

    def slow_check(original, rewrite):
        """Stand in for a g++ build and bench."""
        time.sleep(1.0)
        return {"verdict": "PASS", "message": "PASS", "speedup": 2.0, "within_noise": False, "first_diff": None,
                "original": {"status": "ran", "errors": ""}, "rewrite": {"status": "ran", "errors": ""}}

    monkeypatch.setattr(mcp_server.verify, "check", slow_check)
    done = []

    async def call(name, args):
        """Call one tool through the server, as a client request would, and note when it finished."""
        await mcp_server.server.call_tool(name, args)
        done.append(name)

    async def both():
        """Start the slow check, then a lookup, at the same time."""
        await asyncio.gather(call("compile_and_bench", {"original": "a", "rewrite": "b"}),
                             call("lookup_pattern", {"pattern_id": "node_container"}))

    asyncio.run(both())
    assert done == ["lookup_pattern", "compile_and_bench"]
