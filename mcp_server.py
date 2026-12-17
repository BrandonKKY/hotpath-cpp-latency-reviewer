"""MCP server (Day 7): lets an MCP client (Claude Desktop, MCP Inspector) check a rewrite with g++ and look up a pattern.

Run: python mcp_server.py (speaks MCP over stdin/stdout; nothing else may print to stdout).
"""

import asyncio
import glob
import os

from mcp.server.fastmcp import FastMCP

import verify
from schema import CATALOG, CATALOG_IDS

KNOWLEDGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge")
server = FastMCP("hotpath")


@server.tool()
async def compile_and_bench(original: str, rewrite: str) -> dict:
    """Build both versions of `uint64_t run(const std::vector<uint64_t>& input)` with g++ -O2, run them on the same 10 fixed and 100 generated inputs, compare outputs and time them."""
    # On a worker thread: the build and bench take seconds, and the server must keep answering pings and cancels.
    r = await asyncio.to_thread(verify.check, original, rewrite)  # never raises: problems come back in "message"
    return {"verdict": r["verdict"], "message": r["message"], "speedup": r["speedup"],
            "within_noise": r["within_noise"], "first_diff": r["first_diff"],
            "original_status": r["original"]["status"], "original_errors": r["original"]["errors"],
            "rewrite_status": r["rewrite"]["status"], "rewrite_errors": r["rewrite"]["errors"]}


@server.tool()
def lookup_pattern(pattern_id: str) -> str:
    """Return one latency pattern's catalog entry and knowledge note (e.g. node_container), or the valid ids if it is unknown."""
    entry = next((p for p in CATALOG if p["id"] == pattern_id.strip()), None)
    if entry is None:
        return f"Unknown pattern id {pattern_id!r}. Valid ids: {', '.join(CATALOG_IDS)}"
    text = "\n".join(f"{k}: {entry[k]}" for k in ("id", "name", "category", "problem", "code_smell", "fix", "caveat"))
    for path in glob.glob(os.path.join(KNOWLEDGE_DIR, f"*_{entry['id']}.md")):
        try:
            with open(path, encoding="utf-8") as f:
                text += "\n\n" + f.read()
        except OSError as e:
            text += f"\n\n(knowledge note couldn't be read: {e})"
    return text


if __name__ == "__main__":
    server.run()  # stdio transport
