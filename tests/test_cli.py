"""Tests for hotpath_cli.py: the detector-only gate for pre-commit and CI (exit codes, baseline, SARIF)."""

import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import hotpath_cli  # noqa: E402
from schema import CATALOG_IDS  # noqa: E402

CLI = os.path.join(ROOT, "hotpath_cli.py")
CLEAN = os.path.join(ROOT, "evals", "snippets", "c01_clean_weighted_sum.cpp")
MAP_BOOK = os.path.join(ROOT, "examples", "map_orderbook.cpp")
NODE_LINE = "std::map<double, int*, std::greater<double>> book;  // price -> heap-allocated size"


def run_cli(*args, cwd=ROOT):
    """Run the CLI as a user would and return the finished process (exit code, stdout, stderr)."""
    return subprocess.run([sys.executable, CLI, *args], cwd=cwd, capture_output=True, text=True, timeout=60)


def copy_book(folder):
    """Copy the map order book example into folder and return its new path."""
    return shutil.copy(MAP_BOOK, os.path.join(folder, "book.cpp"))


def test_clean_snippet_exits_0_with_no_findings():
    """A snippet with no detector hit prints no finding lines and exits 0."""
    r = run_cli("check", CLEAN)
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_detector_hit_exits_1_and_prints_file_line_pattern_evidence():
    """The std::map order book is reported as file:line: pattern_id: evidence and fails the gate."""
    r = run_cli("check", "examples/map_orderbook.cpp")
    assert r.returncode == 1, r.stderr
    assert f"examples/map_orderbook.cpp:9: node_container: {NODE_LINE}" in r.stdout.splitlines()


def test_baseline_hides_known_findings_and_still_reports_a_new_one(tmp_path, monkeypatch):
    """Findings written to the baseline pass; a finding added afterwards still fails the gate."""
    monkeypatch.chdir(tmp_path)
    copy_book(tmp_path)
    assert hotpath_cli.main(["check", "book.cpp", "--write-baseline", "base.json"]) == 0
    assert hotpath_cli.main(["check", "book.cpp", "--baseline", "base.json"]) == 0
    with open("book.cpp", "a+", encoding="utf-8") as f:
        f.write("std::set<int> seen;\n")
        f.seek(0)
        last = len(f.read().splitlines())
    r = run_cli("check", "book.cpp", "--baseline", "base.json", cwd=tmp_path)
    assert r.returncode == 1
    assert r.stdout.splitlines() == [f"book.cpp:{last}: node_container: std::set<int> seen;"]


def test_baseline_survives_a_blank_line_inserted_above_the_finding(tmp_path, monkeypatch):
    """The baseline keys on the line text, not its number, so shifting every finding down one line still passes."""
    monkeypatch.chdir(tmp_path)
    copy_book(tmp_path)
    assert hotpath_cli.main(["check", "book.cpp", "--write-baseline", "base.json"]) == 0
    with open("book.cpp", encoding="utf-8") as f:
        text = f.read()
    with open("book.cpp", "w", encoding="utf-8") as f:
        f.write("\n" + text)
    r = run_cli("check", "book.cpp", "--baseline", "base.json", cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_second_copy_of_an_accepted_line_is_new(tmp_path, monkeypatch, capsys):
    """One baseline entry covers one finding: pasting the same bad line again is reported."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.cpp").write_text("#include <map>\nstd::map<int, int> m;\n", encoding="utf-8")
    assert hotpath_cli.main(["check", "a.cpp", "--write-baseline", "base.json"]) == 0
    (tmp_path / "a.cpp").write_text("#include <map>\nstd::map<int, int> m;\nstd::map<int, int> m;\n", encoding="utf-8")
    capsys.readouterr()
    assert hotpath_cli.main(["check", "a.cpp", "--baseline", "base.json"]) == 1
    assert capsys.readouterr().out.splitlines() == ["a.cpp:3: node_container: std::map<int, int> m;"]


def test_missing_file_exits_2_with_a_message_and_no_traceback():
    """A file that doesn't exist is a read error: exit 2, a one-line message naming it."""
    r = run_cli("check", "no_such_file.cpp")
    assert r.returncode == 2
    assert "can't read no_such_file.cpp" in r.stderr and "Traceback" not in r.stderr


def test_bad_baseline_and_bad_usage_exit_2_without_a_traceback(tmp_path):
    """A baseline that isn't one, and a missing command, both exit 2 with a message."""
    (tmp_path / "base.json").write_text("[1, 2]", encoding="utf-8")
    r = run_cli("check", CLEAN, "--baseline", str(tmp_path / "base.json"))
    assert r.returncode == 2 and "isn't a HotPath baseline" in r.stderr and "Traceback" not in r.stderr
    r = run_cli()
    assert r.returncode == 2 and "usage:" in r.stderr and "Traceback" not in r.stderr


def test_sarif_has_the_required_2_1_0_shape(tmp_path):
    """The SARIF log has version, tool.driver (name HotPath, catalog rules) and located warning results."""
    out = tmp_path / "out.sarif"
    r = run_cli("check", "examples/map_orderbook.cpp", "--sarif", str(out))
    assert r.returncode == 1
    log = json.loads(out.read_text(encoding="utf-8"))
    assert log["version"] == "2.1.0" and "$schema" in log and len(log["runs"]) == 1
    driver = log["runs"][0]["tool"]["driver"]
    assert driver["name"] == "HotPath"
    assert [rule["id"] for rule in driver["rules"]] == CATALOG_IDS
    assert all(isinstance(rule["name"], str) and rule["name"] for rule in driver["rules"])
    results = log["runs"][0]["results"]
    assert len(results) == len(r.stdout.splitlines()) > 0
    for res in results:
        assert res["ruleId"] in CATALOG_IDS and res["level"] == "warning" and res["message"]["text"]
        loc = res["locations"][0]["physicalLocation"]
        assert loc["artifactLocation"]["uri"] == "examples/map_orderbook.cpp"
        assert isinstance(loc["region"]["startLine"], int) and loc["region"]["startLine"] >= 1
    assert {"ruleId": "node_container", "startLine": 9} in [
        {"ruleId": x["ruleId"], "startLine": x["locations"][0]["physicalLocation"]["region"]["startLine"]}
        for x in results]
