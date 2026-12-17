"""Offline tests for evals/compare.py: paired counts, exact McNemar p and the keep rule's guard."""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.compare import compare, main, mcnemar_p  # noqa: E402


def row(name, marks):
    """Return a minimal eval row with these (pattern_id, outcome, line) marks."""
    return {"name": name, "marks": marks}


def write_run(tmp_path, filename, rows, set_name="tuning"):
    """Save rows the way `evals/run.py --json` does and return the path."""
    path = tmp_path / filename
    path.write_text(json.dumps({"set": set_name, "model": "m", "rows": rows}), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("b, c, p", [(0, 0, 1.0), (6, 0, 0.03125), (3, 3, 1.0), (5, 1, 0.21875), (1, 0, 1.0)])
def test_exact_mcnemar_p_matches_the_binomial_by_hand(b, c, p):
    """6 changes all one way: 2 * (1/2)^6 = 0.03125; 5 vs 1: 2 * (1 + 6) / 64 = 0.21875."""
    assert mcnemar_p(b, c) == pytest.approx(p)


def test_compare_counts_each_kind_of_change_once():
    """Found-then-missed, missed-then-found, new and vanished false positives are each paired by snippet."""
    before = [row("a", [("node_container", "tp", 2), ("missing_reserve", "fn", None)]),
              row("b", [("expensive_division", "fp", 7)])]
    after = [row("a", [("node_container", "fn", None), ("missing_reserve", "tp", 5)]),
             row("b", [("copy_by_value", "fp", 3)])]
    r = compare(before, after)
    assert r["fixed"] == [("a", "missing_reserve")] and r["broken"] == [("a", "node_container")]
    assert r["new_fp"] == [("b", "copy_by_value", 3)] and r["removed_fp"] == [("b", "expensive_division", 7)]
    assert r["guard_ok"]


def test_two_newly_missed_issues_break_the_guard(tmp_path, capsys):
    """The keep rule allows one lost finding; a second exits 2 and prints BROKEN."""
    before = [row("a", [("node_container", "tp", 2)]), row("b", [("missing_reserve", "tp", 4)])]
    after = [row("a", [("node_container", "fn", None)]), row("b", [("missing_reserve", "fn", None)])]
    assert main([write_run(tmp_path, "b.json", before), write_run(tmp_path, "a.json", after)]) == 2
    assert "BROKEN" in capsys.readouterr().out


def test_identical_runs_have_no_changes_and_p_of_one(tmp_path, capsys):
    """A run compared with itself: nothing discordant, both p = 1.000, guard holds."""
    rows = [row("a", [("node_container", "tp", 2), ("copy_by_value", "fp", 9)])]
    path = write_run(tmp_path, "r.json", rows)
    assert main([path, path]) == 0
    out = capsys.readouterr().out
    assert out.count("p = 1.000") == 2 and "holds" in out


@pytest.mark.parametrize("after_set, after_names, message", [("heldout", ["a"], "different sets"),
                                                             ("tuning", ["a", "z"], "different snippets")])
def test_runs_that_cannot_be_paired_are_refused(tmp_path, capsys, after_set, after_names, message):
    """Pairing needs the same set and the same snippets; anything else exits 1 with the reason."""
    before = write_run(tmp_path, "b.json", [row("a", [])])
    after = write_run(tmp_path, "a.json", [row(n, []) for n in after_names], after_set)
    assert main([before, after]) == 1
    assert message in capsys.readouterr().out


def test_missing_file_is_a_clear_error(tmp_path, capsys):
    """A wrong path exits 1 and says how to make the file."""
    assert main([str(tmp_path / "nope.json"), str(tmp_path / "nope2.json")]) == 1
    assert "--json" in capsys.readouterr().out


@pytest.mark.parametrize("after_marks", [[("node_container", "fn", None)], [("node_container", "tp", 2), ("copy_by_value", "fp", 9)]])
def test_strict_breaks_on_one_lost_issue_or_one_new_fp(tmp_path, capsys, after_marks):
    """The default guard allows one lost issue or new FP; --strict (the deterministic detectors in CI) allows none."""
    before = write_run(tmp_path, "b.json", [row("a", [("node_container", "tp", 2)])])
    after = write_run(tmp_path, "a.json", [row("a", after_marks)])
    assert main([before, after]) == 0
    assert main(["--strict", before, after]) == 2
    assert "newly missed <= 0 and new FP <= 0): BROKEN" in capsys.readouterr().out


def test_strict_still_passes_an_unchanged_run(tmp_path):
    """--strict on identical runs exits 0, so CI is green when nothing changed."""
    path = write_run(tmp_path, "r.json", [row("a", [("node_container", "tp", 2), ("copy_by_value", "fp", 9)])])
    assert main(["--strict", path, path]) == 0
