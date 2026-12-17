"""Offline tests for the Gradio handler in app.py (no model calls, no browser)."""

import json
import os
import sys

import shutil

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import load_example, md_escape, run_optimize, run_review, verify_report  # noqa: E402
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
    assert len(browser_only) == 4  # the three demo buttons + Review clearing the optimize log
    assert len(server) == 3  # Review, the verify step chained after it, Optimize


def fake_check(original, rewrite, verdict="PASS", rewrite_status="ran", speedup=4.2, message="PASS: same output on all 5 inputs."):
    """Return a check()-shaped result without g++, for testing the page text."""
    def version(status):
        """One version's part of the result."""
        ran = status == "ran"
        return {"status": status, "errors": "" if ran else "snippet.cpp:1:1: error: <bad> & worse",
                "cases": [("n=0", "0"), ("n=65536", "123")] if ran else [], "times": [2.0e6] if ran else []}
    return {"original": version("ran"), "rewrite": version(rewrite_status), "verdict": verdict,
            "first_diff": None, "speedup": speedup, "within_noise": speedup is not None and 1 / 1.35 <= speedup <= 1.35,
            "message": message, "seconds": 1.0}


FINDINGS = [[9, "high", "node_container", "", "", ""], [14, "medium", "missing_reserve", "", "", ""]]


def test_verify_report_pass_shows_expected_and_measured():
    """A PASS shows the AI's highest expected impact next to the measured speed-up."""
    verdict, rows, output = verify_report("a", "b", FINDINGS, check_fn=fake_check)
    assert "**AI expected:** high impact (2 findings)" in verdict
    assert "4.2x faster" in verdict and "PASS" in verdict
    assert rows[0][:2] == ["Original", "ran"] and rows[1][4] == "4.20x"
    assert output == ""


def test_verify_report_fail_is_shown_and_escaped():
    """A FAIL shows check()'s message through md_escape, and the failing version's errors in the output box."""
    verdict, rows, output = verify_report(
        "a", "b", FINDINGS, check_fn=lambda o, r: fake_check(o, r, verdict="FAIL", rewrite_status="crashed", speedup=None,
                                                              message="FAIL: rewrite crashed on input n=1: abort() <x>"))
    assert "**FAIL**" in verdict and "&lt;x&gt;" in verdict
    assert rows[1][1] == "crashed"
    assert rows[0][3] == "" and rows[1][3] == ""  # no times on a FAIL, so a wrong answer can't look fast
    assert output.startswith("// Rewrite") and "<bad> & worse" in output


def test_verify_report_within_noise_claims_no_speedup():
    """A speed-up inside the noise band is reported as no measurable difference, not as 'faster'."""
    verdict, _, _ = verify_report("a", "b", FINDINGS, check_fn=lambda o, r: fake_check(o, r, speedup=1.1))
    assert "no measurable difference" in verdict and "faster" not in verdict


def test_verify_report_without_findings_or_rewrite():
    """No findings and no verdict (e.g. not_cpp): no 'AI expected' claim, the message is still shown."""
    verdict, rows, _ = verify_report("a", "", [], check_fn=lambda o, r: fake_check(
        o, r, verdict=None, rewrite_status="no_code", speedup=None, message="Nothing to compare: no rewrite ran."))
    assert "AI expected" not in verdict and "Nothing to compare" in verdict
    assert rows[1][1] == "nothing to run"


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ not on PATH")
def test_broken_demo_shows_real_gxx_error():
    """The broken.cpp demo shows g++'s own error with its line number, as the page will."""
    verdict, rows, output = verify_report(load_example("broken.cpp"), "", [])
    assert rows[0][1] == "does NOT compile"
    assert "snippet.cpp:7:40: error: expected ';' before 'return'" in output


def test_review_click_chains_verify_with_then():
    """Verify runs after Review on code, rewrite and findings, and also after a failed review (.then, not .success)."""
    pytest.importorskip("gradio")
    from app import build_ui
    deps = [e for e in build_ui().config["dependencies"] if e.get("backend_fn")]
    verify_step = next(e for e in deps if e.get("trigger_after") is not None)
    review = next(e for e in deps if e["id"] == verify_step["trigger_after"])
    assert len(verify_step["inputs"]) == 3 and len(verify_step["outputs"]) == 3
    assert len(review["outputs"]) == 5  # the Review handler (summary, table, dropped, rewrite, info), not Optimize
    assert verify_step["trigger_only_on_success"] is False


def test_optimize_shows_the_decision_and_every_round():
    """A fix that resends the same rewrite ends in ESCALATE, with each round listed on the page."""
    def check_fn(original, rewrite):
        """Every rewrite fails the same way."""
        return fake_check(original, rewrite, verdict="FAIL", speedup=None,
                          message="FAIL: different output on input n=1 (original 1, rewrite 0).")
    out = run_optimize(CODE, ask_fn=fake_ask, check_fn=check_fn)
    summary, rows, rounds, verdict = out[0], out[1], out[5], out[6]
    assert "Status:** ok" in summary and rows
    assert "Optimize: ESCALATE" in rounds and "1. the review" in rounds
    assert "already tried" in rounds  # fake_ask's fix resends the review's rewrite
    assert "**FAIL**" in verdict


def test_optimize_with_the_model_down_shows_an_error_not_a_traceback():
    """Ollama down: the page gets the reason and empty outputs, and nothing raises."""
    out = run_optimize(CODE, ask_fn=failing_ask, check_fn=fake_check)
    assert out[0].startswith("**Error:**") and "isn" in out[0] and "Optimize: STOP" in out[5]
    assert len(out) == 9
    assert out[7][0][1] == "ran", "the original is still built and run when the model is down, like Review"


def test_a_failing_versions_pin_still_shows_the_optimize_result(monkeypatch):
    """If collecting the trace's versions raises, the page still gets the finished Optimize result, just no trace."""
    import versions

    def broken(*args, **kwargs):
        """Fail the way a g++ with undecodable output once did."""
        raise UnicodeDecodeError("cp1252", b"\\x81", 0, 1, "undefined")
    monkeypatch.setattr(versions, "collect", broken)
    out = run_optimize(CODE, ask_fn=fake_ask, check_fn=fake_check)
    assert "Unexpected error" not in out[0]
