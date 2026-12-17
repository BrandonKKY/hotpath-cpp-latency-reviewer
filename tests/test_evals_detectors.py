"""Offline tests for `evals/run.py --detectors-only`: the detectors are scored alone, with no model and no g++."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.run import evaluate_detectors, main  # noqa: E402
import providers  # noqa: E402

HEAD = "uint64_t run(const std::vector<uint64_t>& input) {\n"


def no_model(*args, **kwargs):
    """Stand in for the model and the compiler: fail the test if --detectors-only ever calls either."""
    raise AssertionError("--detectors-only must not call the model or g++")


def test_detector_findings_are_scored_like_the_models():
    """A detector hit on the labelled line is a TP; a pattern nobody found is an FN; nothing else is reported."""
    code = HEAD + "  std::map<int, int> book;\n  return 0;\n}\n"
    case = {"name": "a", "code": code, "expect": {"node_container": [2], "missing_reserve": [3]}, "allow": {}}
    row = evaluate_detectors(case)
    assert sorted(row["marks"]) == [("missing_reserve", "fn", None), ("node_container", "tp", 2)]


def test_detector_findings_pass_the_keyword_gate_before_scoring(monkeypatch):
    """A candidate whose gate fails is dropped and counted, not scored (same check as the model's findings)."""
    import evals.run as run
    monkeypatch.setattr(run, "detect", lambda code: [
        {"pattern_id": "missing_reserve", "line": 2, "evidence": "std::map<int, int> book;"}])  # no push_back near
    code = HEAD + "  std::map<int, int> book;\n  return 0;\n}\n"
    row = evaluate_detectors({"name": "a", "code": code, "expect": {}, "allow": {}})
    assert row["marks"] == [] and row["dropped"] == ["keyword gate"]


def test_main_detectors_only_never_calls_the_model(capsys, monkeypatch):
    """`--set tuning --detectors-only` (the CI's exact command) prints the tables without a model or rewrite check."""
    monkeypatch.setattr(providers, "OLLAMA_MODEL", providers.OLLAMA_MODEL)
    assert main(["--set", "tuning", "--detectors-only"], ask_fn=no_model, check_fn=no_model) == 0
    out = capsys.readouterr().out
    assert "set: tuning" in out and "model detectors-only:" in out and "ALL" in out
    assert "Rewrites on" not in out
