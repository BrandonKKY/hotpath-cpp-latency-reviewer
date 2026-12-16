"""Offline tests for run traces: an Optimize run leaves one JSON line per step, and a save failure never breaks it."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import runlog  # noqa: E402
from app import run_optimize  # noqa: E402
from providers import fake_ask  # noqa: E402
from tests.test_app import fake_check  # noqa: E402  (a check()-shaped PASS without g++)

CODE = "#include <cstdint>\n#include <vector>\nuint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n"


def read_trace():
    """Return the events of the only trace written under runlog.RUNS_DIR."""
    (run_id,) = os.listdir(runlog.RUNS_DIR)
    with open(os.path.join(runlog.RUNS_DIR, run_id, "trace.jsonl"), encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def test_optimize_run_writes_input_review_check_and_decision():
    """One run gives the steps in order, ending in the decision, and the page says where the trace is."""
    out = run_optimize(CODE, ask_fn=fake_ask, check_fn=fake_check)
    events = read_trace()
    assert [e["step"] for e in events] == ["input", "review", "check", "decision"]
    assert events[0]["code"] == CODE and events[2]["verdict"] == "PASS" and events[3]["decision"] == "ACCEPT"
    assert "trace: `" in out[4]


def test_unwritable_runs_folder_still_returns_the_result(monkeypatch, tmp_path):
    """If the trace can't be saved (runs/ is a file here), the run's result is shown without a trace path."""
    blocker = tmp_path / "blocked"
    blocker.write_text("not a folder")
    monkeypatch.setattr(runlog, "RUNS_DIR", str(blocker))
    out = run_optimize(CODE, ask_fn=fake_ask, check_fn=fake_check)
    assert out[0].startswith("**Status:**") and "trace:" not in out[4]
