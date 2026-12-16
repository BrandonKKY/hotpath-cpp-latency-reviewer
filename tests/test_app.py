"""Offline tests for the Gradio handler in app.py (no model calls, no browser)."""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import load_example, run_review  # noqa: E402
from providers import ProviderError, fake_ask  # noqa: E402

CODE = "uint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n"


def failing_ask(prompt, **kwargs):
    """Pretend provider that is down, like Ollama not running."""
    raise ProviderError("Ollama isn't running. Start it and try again.")


def test_valid_review_fills_table_and_rewrite():
    """A good review gives one table row per finding, the rewrite and the model name."""
    summary, rows, dropped, rewrite, info = run_review(CODE, ask_fn=fake_ask)
    assert rows == [[2, "medium", "short_circuit", "return input.size();",
                     "The expensive check runs before the cheap one.",
                     "Put the cheap, usually-false condition first in the &&."]]
    assert "return 0;" in rewrite
    assert "fake" in info
    assert dropped == ""


def ungrounded_ask(prompt, **kwargs):
    """Pretend provider whose only finding quotes evidence that isn't in the code."""
    result = fake_ask(prompt, json_mode=True)
    answer = json.loads(result["answer"])
    answer["findings"][0]["evidence"] = "made_up_call(price);"
    result["answer"] = json.dumps(answer)
    return result


def test_ungrounded_finding_is_shown_as_dropped_not_as_a_finding():
    """A finding with made-up evidence leaves the table and is listed under a Dropped heading."""
    summary, rows, dropped, _, _ = run_review(CODE, ask_fn=ungrounded_ask)
    assert rows == []
    assert dropped.startswith("**Dropped")
    assert "line 2" in dropped and "made_up_call" in dropped


def test_provider_error_becomes_message_not_traceback():
    """A provider failure shows its friendly message and empty results."""
    summary, rows, dropped, rewrite, info = run_review(CODE, ask_fn=failing_ask)
    assert "isn't running" in summary
    assert rows == [] and rewrite == "" and info == ""


def test_empty_input_asks_for_code():
    """Clicking Review on an empty box asks for code instead of calling the model."""
    summary, rows, _, _, _ = run_review("   ", ask_fn=failing_ask)
    assert "Paste a C++ function" in summary
    assert rows == []


def test_load_example_reads_demo_file():
    """The demo buttons load the snippet text from examples/."""
    assert "std::map" in load_example("map_orderbook.cpp")
