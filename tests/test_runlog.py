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
    assert [e["step"] for e in events] == ["versions", "input", "review", "check", "decision"]
    assert events[1]["code"] == CODE and events[3]["verdict"] == "PASS" and events[4]["decision"] == "ACCEPT"
    assert "trace: `" in out[4]


def test_unwritable_runs_folder_still_returns_the_result(monkeypatch, tmp_path):
    """If the trace can't be saved (runs/ is a file here), the run's result is shown without a trace path."""
    blocker = tmp_path / "blocked"
    blocker.write_text("not a folder")
    monkeypatch.setattr(runlog, "RUNS_DIR", str(blocker))
    out = run_optimize(CODE, ask_fn=fake_ask, check_fn=fake_check)
    assert out[0].startswith("**Status:**") and "trace:" not in out[4]


def test_trace_on_another_drive_is_shown_in_full(monkeypatch):
    """On Windows relpath raises ValueError across drives; the page shows the full path instead of crashing."""
    import app

    def other_drive(path):
        """Behave like relpath with the cwd on D: and the trace on C:."""
        raise ValueError("path is on mount 'C:', start on mount 'D:'")

    monkeypatch.setattr(app.os.path, "relpath", other_drive)
    out = run_optimize(CODE, ask_fn=fake_ask, check_fn=fake_check)
    assert "trace: `" in out[4] and os.path.join("runs", "") in out[4]


def test_sampled_rewrites_appear_in_the_trace():
    """Each sample best_of checked is a "sample" event between the review and round 1."""
    r = {"review": None, "samples": [{"rewrite": "x", "check": {"verdict": "FAIL", "message": "FAIL: a"}}],
         "rounds": [], "decision": "STOP", "reason": "r", "seconds": 1.0, "tokens_in": 1, "tokens_out": 1}
    steps = [e["step"] for e in runlog.optimize_events("code", r)]
    assert steps == ["versions", "input", "sample", "decision"]


VERSION_FIELDS = {"step", "model", "model_digest", "system_prompt_sha", "fix_system_prompt_sha", "catalog_sha", "gxx",
                  "git_commit", "replay"}


def test_trace_starts_with_one_versions_event_with_every_pin():
    """The first event pins model, digest, prompt and catalog hashes, g++, commit and replay; there is only one."""
    run_optimize(CODE, ask_fn=fake_ask, check_fn=fake_check)
    events = read_trace()
    assert set(events[0]) == VERSION_FIELDS and [e["step"] for e in events].count("versions") == 1
    v = events[0]
    assert v["model"] == "fake" and v["model_digest"] == "test-digest" and v["replay"] is False
    assert all(len(v[k]) == 12 for k in ("system_prompt_sha", "fix_system_prompt_sha", "catalog_sha"))
    assert v["gxx"] and v["git_commit"]


def test_versions_say_replay_when_a_cassette_folder_is_given():
    """optimize_events with a replay folder marks the trace as replayed."""
    r = {"review": None, "samples": [], "rounds": [], "decision": "STOP", "reason": "r", "seconds": 1.0,
         "tokens_in": 0, "tokens_out": 0}
    assert runlog.optimize_events("code", r, replay_dir="cass")[0]["replay"] is True
