"""Offline tests for the Gradio handler in app.py (no model calls, no browser)."""

import json
import os
import sys

import shutil

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import compile_report, load_example, md_escape, run_review  # noqa: E402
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
    assert "line 2" in dropped and md_escape("made_up_call(price);") in dropped


def test_md_escape_keeps_cpp_literal():
    """Template brackets, pointers and backticks are escaped instead of read as HTML or Markdown."""
    assert md_escape("std::map<double, int*> a_b `x`") == r"std::map&lt;double, int\*&gt; a\_b \`x\`"


def test_model_message_is_escaped_in_summary():
    """The model's free-text message goes through md_escape before reaching the page."""
    def ask(prompt, **kwargs):
        """Fake review whose message holds C++ that Markdown would mangle."""
        result = fake_ask(prompt, json_mode=True)
        answer = json.loads(result["answer"])
        answer["message"] = "Replace std::map<double, int*> with a flat array"
        result["answer"] = json.dumps(answer)
        return result

    summary, _, _, _, _ = run_review(CODE, ask_fn=ask)
    assert "std::map&lt;double, int\\*&gt;" in summary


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


def test_unexpected_error_is_caught_too():
    """A bug-type exception (not ProviderError) still becomes a message, never a traceback."""
    def broken_ask(prompt, **kwargs):
        """Pretend provider with a bug in it."""
        raise KeyError("x")

    summary, rows, _, rewrite, _ = run_review(CODE, ask_fn=broken_ask)
    assert "Unexpected error" in summary
    assert rows == [] and rewrite == ""


def test_load_example_reads_file_or_explains():
    """load_example returns a demo's text, or a C++ comment when the file is missing."""
    assert "std::map" in load_example("map_orderbook.cpp")
    assert load_example("nope.cpp").startswith("// Couldn't load nope.cpp")


def test_ui_builds_with_installed_gradio():
    """Building the page catches Gradio API changes that pytest would otherwise miss."""
    pytest.importorskip("gradio")
    from app import build_ui
    assert build_ui() is not None


def test_demo_buttons_run_in_browser_only():
    """Demo loads have no server call, so a fast Review click can't send the old empty box (the step 5 race)."""
    pytest.importorskip("gradio")
    from app import build_ui
    events = build_ui().config["dependencies"]
    browser_only = [e for e in events if e.get("js") and not e.get("backend_fn")]
    server = [e for e in events if e.get("backend_fn")]
    assert len(browser_only) == 3  # the three demo buttons
    assert len(server) == 2  # Review, then the compile chained after it


def fake_compile(source):
    """Pretend compiler: code containing 'BROKEN' fails with a g++-style error."""
    if "BROKEN" in source:
        return {"ok": False, "errors": "snippet.cpp:1:1: error: 'BROKEN' does not name a type", "seconds": 0.2}
    return {"ok": True, "errors": "", "seconds": 0.1}


def test_compile_report_shows_both_results():
    """Both versions get a status; only the failing one adds g++ output, labelled with which it was."""
    status, output = compile_report("int ok;", "BROKEN", compile_fn=fake_compile)
    assert "Original: compiles" in status and "Rewrite: **does NOT compile**" in status
    assert output.startswith("// Rewrite") and "BROKEN" in output and "Original" not in output


def test_compile_report_skips_missing_rewrite():
    """A not_cpp review has no rewrite: it says so instead of compiling an empty box."""
    status, output = compile_report("BROKEN", "", compile_fn=fake_compile)
    assert "Rewrite: nothing to compile" in status
    assert output.startswith("// Original")


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not on PATH")
def test_broken_demo_shows_real_gxx_error():
    """The broken.cpp demo shows g++'s own error with its line number, as the page will."""
    status, output = compile_report(load_example("broken.cpp"), "")
    assert "Original: **does NOT compile**" in status
    assert "snippet.cpp:7:40: error: expected ';' before 'return'" in output


def test_review_click_chains_compile_with_then():
    """The compile runs after Review on code + rewrite, and also after a failed review (.then, not .success)."""
    pytest.importorskip("gradio")
    from app import build_ui
    deps = [e for e in build_ui().config["dependencies"] if e.get("backend_fn")]
    review, compile_step = deps
    assert len(compile_step["inputs"]) == 2 and len(compile_step["outputs"]) == 2
    assert compile_step["trigger_after"] == review["id"] and compile_step["trigger_only_on_success"] is False
