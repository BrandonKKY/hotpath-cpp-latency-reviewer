"""Tests for bench/aa_noise.py: the A/A noise report's arithmetic (no timing is asserted)."""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Loaded by path: bench/ is a folder of scripts, not a package (and a bare `import aa_noise` looks third-party).
_spec = importlib.util.spec_from_file_location("aa_noise", os.path.join(ROOT, "bench", "aa_noise.py"))
aa_noise = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aa_noise)


def test_spread_is_symmetric():
    """1.25x faster and 1.25x slower are the same distance from identical."""
    assert aa_noise.spread(1.25) == aa_noise.spread(1 / 1.25) == 1.25


def test_report_gives_p95_and_max_per_estimator():
    """20 trials with spreads 1.01..1.20: p95 is the 19th (1.19), max 1.20, both per snippet and overall."""
    rows = [{"best run median": 1 + k / 100, "pooled median": 1 / (1 + k / 100), "min_call_ns": 60000.0}
            for k in range(1, 21)]
    text = aa_noise.report({"x.cpp": rows})
    assert "x.cpp" in text and "ALL" in text
    assert text.count("  1.190   1.200") == 4  # 2 estimators x (snippet row + ALL row)
    assert "600 ticks" in text


def test_eval_snippets_cover_tuning_and_heldout_but_never_the_lockbox():
    """--evals uses all 42 tuning + held-out snippets and no lockbox file."""
    paths = aa_noise.eval_snippets()
    assert len(paths) == 42 and not any("lockbox" in p for p in paths)
