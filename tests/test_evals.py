"""Offline tests for the eval set (labels match the snippets) and the eval scorer (no model calls)."""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.run import LabelError, load_cases  # noqa: E402
from verify import compile_code  # noqa: E402

SNIPPET = "#include <map>\nstd::map<int, int> book;\nint x = 1;\n"


def write_set(tmp_path, labels, files=None):
    """Write a small eval set (labels.json + snippets) into tmp_path and return (snippets_dir, labels_path)."""
    snippets = tmp_path / "snippets"
    snippets.mkdir()
    for name, code in (files or {"a": SNIPPET}).items():
        (snippets / f"{name}.cpp").write_text(code, encoding="utf-8")
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps(labels), encoding="utf-8")
    return str(snippets), str(labels_path)


def test_real_eval_set_loads_with_clean_and_issue_snippets():
    """The shipped set has 12-15 snippets, at least 3 clean ones, and every label resolves to one line."""
    cases = load_cases()
    clean = [c for c in cases if not c["expect"]]
    assert 12 <= len(cases) <= 15
    assert len(clean) >= 3


@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c["name"])
def test_every_snippet_compiles(case):
    """A snippet that doesn't compile can't be reviewed fairly or have its rewrite checked."""
    result = compile_code(case["code"])
    assert result["ok"], result["errors"]


def test_anchor_resolves_to_its_line(tmp_path):
    """An anchor's text gives the line number findings are matched against."""
    cases = load_cases(*write_set(tmp_path, {"a": {"expect": {"node_container": ["std::map"]}, "allow": {}}}))
    assert cases[0]["expect"] == {"node_container": [2]}


def test_unknown_pattern_id_is_refused(tmp_path):
    """A label with an id the model can't even answer with would make recall wrong."""
    with pytest.raises(LabelError, match="not_a_pattern"):
        load_cases(*write_set(tmp_path, {"a": {"expect": {"not_a_pattern": ["std::map"]}, "allow": {}}}))


@pytest.mark.parametrize("anchor", ["std::vector", "int"])  # on no line / on two lines
def test_anchor_must_be_on_exactly_one_line(tmp_path, anchor):
    """A missing or ambiguous anchor would score findings against the wrong line."""
    with pytest.raises(LabelError, match="expected exactly 1"):
        load_cases(*write_set(tmp_path, {"a": {"expect": {"node_container": [anchor]}, "allow": {}}}))


def test_snippet_without_labels_is_refused(tmp_path):
    """Every snippet must be labelled, or it silently drops out of the scores."""
    with pytest.raises(LabelError, match="without labels"):
        load_cases(*write_set(tmp_path, {"a": {"expect": {}, "allow": {}}}, {"a": SNIPPET, "b": SNIPPET}))
