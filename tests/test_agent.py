"""Offline tests for the optimize loop's decisions (scripted model and scripted check, no g++ or Ollama)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent import MAX_FIXES, optimize  # noqa: E402
from providers import ProviderError, fake_ask  # noqa: E402

CODE = "uint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n"
SIG = "uint64_t run(const std::vector<uint64_t>& input)"


def asker(*fixes):
    """Return an ask function: the first call is fake_ask's review, then one repair answer per fix code."""
    calls = []

    def ask(prompt, **kwargs):
        """Answer the review with fake_ask, then each repair with the next scripted rewrite."""
        calls.append(prompt)
        if len(calls) == 1:
            return fake_ask(prompt, **kwargs)
        code = fixes[len(calls) - 2]
        if isinstance(code, Exception):
            raise code
        return {"answer": json.dumps({"rewritten_code": code, "reason": "r"}), "finish": "stop",
                "model": "s", "tokens_in": 1, "tokens_out": 1}

    ask.calls = calls
    return ask


def checker(*messages):
    """Return a check function giving the scripted messages in order ('PASS...' means PASS)."""
    def check(original, rewrite):
        """Pretend to build and run both versions."""
        msg = messages[min(len(check.calls), len(messages) - 1)]
        check.calls.append(rewrite)
        return {"original": {"status": "ran"}, "verdict": "PASS" if msg.startswith("PASS") else "FAIL",
                "message": msg, "speedup": None, "original_ns": None, "rewrite_ns": None}
    check.calls = []
    return check


def test_failure_is_fed_back_and_a_passing_fix_is_accepted():
    """FAIL on the review's rewrite, the message goes into the repair prompt, the fix passes: ACCEPT."""
    ask = asker(SIG + " { return 1; }")
    r = optimize(CODE, ask, checker("FAIL: different output on input n=1", "PASS: same output"))
    assert r["decision"] == "ACCEPT" and len(r["rounds"]) == 2
    assert "different output on input n=1" in ask.calls[1]


def test_budget_runs_out_with_stop():
    """Every fix fails differently: STOP after MAX_FIXES repair requests."""
    fixes = [SIG + f" {{ return {i + 10}; }}" for i in range(MAX_FIXES)]
    r = optimize(CODE, asker(*fixes), checker(*[f"FAIL: {i}" for i in range(MAX_FIXES + 1)]))
    assert r["decision"] == "STOP" and len(r["rounds"]) == MAX_FIXES + 1


def test_repeated_rewrite_and_repeated_failure_escalate():
    """The same rewrite again, or the same failure twice, is ESCALATE (the feedback isn't helping)."""
    review_rewrite = json.loads(fake_ask("x", json_mode=True)["answer"])["rewritten_code"]
    r = optimize(CODE, asker(review_rewrite), checker("FAIL: a", "FAIL: b"))
    assert r["decision"] == "ESCALATE" and "already tried" in r["reason"]
    r = optimize(CODE, asker(SIG + " { return 7; }"), checker("FAIL: same"))
    assert r["decision"] == "ESCALATE" and "same failure" in r["reason"]


def test_model_errors_stop_without_raising():
    """A failing model call or an unusable fix ends the loop with a message, never an exception."""
    r = optimize(CODE, asker(ProviderError("Ollama isn't running")), checker("FAIL: a"))
    assert r["decision"] == "STOP" and "isn't running" in r["reason"]
    r = optimize(CODE, asker("no signature here"), checker("FAIL: a"))
    assert r["decision"] == "ESCALATE" and "signature" in r["reason"]
