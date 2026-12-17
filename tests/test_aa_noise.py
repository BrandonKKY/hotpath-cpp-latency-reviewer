"""Tests for bench/aa_noise.py: the A/A noise report's arithmetic (no timing is asserted)."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
sys.path.insert(0, ROOT)

import aa_noise  # noqa: E402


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
