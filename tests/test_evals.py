"""Offline tests for the eval set (labels match the snippets) and the eval scorer (no model calls)."""

import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import evals.run as run_module  # noqa: E402
from evals.run import (LOCKBOX_DIR, SETS, bootstrap_by_snippet, load_rows, LabelError, evaluate_case, failure_kind, failure_line, format_report,  # noqa: E402
                       load_cases, lockbox_problem, main, ratio_ci, rewrite_outcome, score_findings, wilson)
import providers  # noqa: E402
from providers import ProviderError  # noqa: E402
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


CASE = {"name": "x", "code": "", "expect": {"node_container": [3], "heap_alloc_in_loop": [7]},
        "allow": {"missing_reserve": [10]}}


def finding(pattern_id, line):
    """Return a finding with only the fields the scorer reads."""
    return {"pattern_id": pattern_id, "line": line}


def test_right_id_on_or_next_to_the_labelled_line_is_a_true_positive():
    """The cited line may be off by one (the grounding check allows the same)."""
    marks = score_findings(CASE, [finding("node_container", 4), finding("heap_alloc_in_loop", 7)])
    assert [m[1] for m in marks] == ["tp", "tp"]


def test_right_id_on_the_wrong_line_is_a_false_positive_and_a_miss():
    """Naming the pattern but pointing at the wrong code (the weak map_orderbook findings) earns nothing."""
    marks = score_findings(CASE, [finding("heap_alloc_in_loop", 3)])
    assert ("heap_alloc_in_loop", "fp", 3) in marks
    assert ("heap_alloc_in_loop", "fn", None) in marks and ("node_container", "fn", None) in marks


def test_duplicate_findings_count_once_and_allowed_ones_not_at_all():
    """Two findings on one expected issue are one TP; an allowed extra is neither right nor wrong."""
    marks = score_findings(CASE, [finding("node_container", 3), finding("node_container", 2),
                                  finding("missing_reserve", 10)])
    outcomes = [m[1] for m in marks]
    assert outcomes.count("tp") == 1 and "allowed" in outcomes and "fp" not in outcomes


def test_any_finding_on_a_clean_snippet_is_a_false_positive():
    """Clean snippets exist to catch a reviewer that always finds something."""
    clean = {"name": "c", "code": "", "expect": {}, "allow": {}}
    assert score_findings(clean, [finding("missing_reserve", 2)]) == [("missing_reserve", "fp", 2)]


@pytest.mark.parametrize("verdict, speedup, within_noise, expected", [
    ("FAIL", None, None, "fail"), (None, None, None, "error"), ("PASS", None, None, "same"),
    ("PASS", 1.2, True, "same"), ("PASS", 3.0, False, "faster"), ("PASS", 0.5, False, "slower")])
def test_rewrite_outcome(verdict, speedup, within_noise, expected):
    """Only a PASS beyond the noise band counts as faster; 'too fast to time' is not a speed-up."""
    assert rewrite_outcome({"verdict": verdict, "speedup": speedup, "within_noise": within_noise}) == expected


def review_answer(findings, rewrite="uint64_t run(const std::vector<uint64_t>& input) { return 0; }"):
    """Return an ask function whose model answers with a valid review holding these findings."""
    def ask(prompt, **kwargs):
        """Reply with the scripted review."""
        full = [{"evidence": e, "pattern_id": pid, "line": line, "problem": "p", "fix": "f", "expected_impact": "high"}
                for pid, line, e in findings]
        answer = {"status": "ok", "findings": full, "rewritten_code": rewrite, "message": "m"}
        return {"answer": json.dumps(answer), "finish": "stop", "model": "fake", "tokens_in": 1, "tokens_out": 1}
    return ask


def fake_check(verdict="PASS", speedup=4.0):
    """Return a check function that records its calls and gives a fixed result."""
    calls = []

    def check(original, rewrite):
        """Record the call and return the fixed result."""
        calls.append((original, rewrite))
        return {"verdict": verdict, "speedup": speedup, "within_noise": False, "message": f"{verdict} msg"}
    check.calls = calls
    return check


REAL = next(c for c in load_cases() if c["name"] == "e01_map_orderbook")


def test_evaluate_case_scores_grounded_findings_and_checks_the_rewrite():
    """One snippet end to end with a fake model: TP for node_container, a miss for heap_alloc, rewrite checked."""
    check = fake_check()
    row = evaluate_case(REAL, review_answer([("node_container", 9, "std::map<double, int*")]), check, rewrites=True)
    # the model found node_container; the heap_alloc_in_loop detector found `new int(size)` on line 15
    assert ("node_container", "tp", 9) in row["marks"] and ("heap_alloc_in_loop", "tp", 15) in row["marks"]
    assert row["rewrite"] == "faster" and row["speedup"] == 4.0 and len(check.calls) == 1


def test_ungrounded_findings_are_dropped_before_scoring():
    """A finding whose quote isn't on its line never reaches the scorer, but the count is reported."""
    row = evaluate_case(REAL, review_answer([("node_container", 20, "std::map<double, int*")]), fake_check(), False)
    assert row["dropped"] == ["evidence"]  # the model's finding is dropped; the node_container detector still finds it
    assert ("node_container", "tp", 9) in row["marks"]


def test_report_says_which_check_dropped_each_finding():
    """A wrong-line missing_reserve is dropped by the keyword gate, and the report names that check."""
    ask = review_answer([("missing_reserve", 15, "book[price] = new int(size);")])
    row = evaluate_case(REAL, ask, fake_check(), rewrites=False)
    assert row["dropped"] == ["keyword gate"]
    assert "dropped: 1 by keyword gate" in format_report([row], "m", rewrites=False)


def test_model_down_scores_every_expected_issue_as_missed():
    """A ProviderError is recorded on the row and the run goes on."""
    def down(prompt, **kwargs):
        """Fail like a stopped Ollama."""
        raise ProviderError("Ollama isn't running.")
    row = evaluate_case(REAL, down, fake_check(), rewrites=True)
    assert row["error"] == "Ollama isn't running." and [m[1] for m in row["marks"]] == ["fn", "fn"]
    assert row["rewrite"] == "none"


def test_main_prints_the_tables(capsys, monkeypatch):
    """The CLI runs every snippet with a fake model and prints per-pattern precision/recall and the rewrite score."""
    monkeypatch.setattr(providers, "OLLAMA_MODEL", providers.OLLAMA_MODEL)  # main() sets it; restore it afterwards
    assert main(["--model", "fake-model"], ask_fn=review_answer([]), check_fn=fake_check("FAIL", None)) == 0
    out = capsys.readouterr().out
    assert "model fake-model: 15 snippets (12 with issues, 3 clean)" in out
    assert "ALL" in out and "precision" in out and "0 faster" in out and "12 fail" in out


def test_main_unknown_snippet_name_is_a_clear_error(capsys, monkeypatch):
    """--only with a typo says what the names are instead of printing an empty table."""
    monkeypatch.setattr(providers, "OLLAMA_MODEL", providers.OLLAMA_MODEL)
    assert main(["--only", "nope"], ask_fn=review_answer([]), check_fn=fake_check()) == 1
    assert "matched no snippet" in capsys.readouterr().out


def test_report_uses_the_geometric_mean_of_real_speed_ups():
    """Speed-ups are ratios, so they are averaged geometrically: 2x and 8x give 4x, not 5x."""
    rows = [{"name": n, "issues": True, "error": "", "dropped": [], "marks": [], "rewrite": "faster", "speedup": s, "fail_kind": "", "check_message": "",
             "seconds": 1.0} for n, s in (("a", 2.0), ("b", 8.0))]
    assert "geometric mean speed-up of those: 4.00x" in format_report(rows, "m", rewrites=True)


@pytest.mark.parametrize("rewrite, first_diff, expected", [
    ({"status": "compile_error"}, None, "compile_error"), ({"status": "crashed"}, None, "crashed"),
    ({"status": "ran"}, "n=7", "wrong output on n=7"), ({"status": "ran"}, "timed inputs", "wrong output on timed inputs")])
def test_failure_kind_names_the_build_status_or_the_input(rewrite, first_diff, expected):
    """A FAIL is either a build/run problem or a wrong answer on a named input; the report needs which."""
    assert failure_kind({"rewrite": rewrite, "first_diff": first_diff}) == expected


def test_report_groups_rewrite_failures_by_kind():
    """Two wrong-output FAILs on different inputs are one kind; each snippet's check message is listed."""
    rows = [{"name": n, "issues": True, "error": "", "dropped": [], "marks": [], "rewrite": "fail", "speedup": None,
             "fail_kind": k, "check_message": f"FAIL: {k}", "seconds": 1.0}
            for n, k in (("a", "wrong output on n=7"), ("b", "wrong output on n=1"), ("c", "compile_error"))]
    report = format_report(rows, "m", rewrites=True)
    assert "Why rewrites failed: 1 compile_error, 2 wrong output" in report
    assert "    c: FAIL: compile_error" in report


@pytest.mark.parametrize("entry", [{"expect": {}}, {"expect": {}, "allow": {}, "extra": {}}, {"expect": [], "allow": {}},
                                   {"expect": {"node_container": "std::map"}, "allow": {}},
                                   {"expect": {"node_container": []}, "allow": {}}])
def test_malformed_label_entry_is_a_clear_error(tmp_path, entry):
    """A missing key is no KeyError, and an anchor written as a string isn't read letter by letter."""
    with pytest.raises(LabelError, match=r"^a\b"):
        load_cases(*write_set(tmp_path, {"a": entry}))


def test_timing_run_change_is_not_called_a_wrong_answer():
    """verify sets first_diff='timing run' when either version's output changes between runs (nondeterminism)."""
    assert failure_kind({"rewrite": {"status": "ran"}, "first_diff": "timing run"}) == "output changed between runs"


HELDOUT = load_cases(*SETS["heldout"])


def test_heldout_set_loads_with_a_clean_snippet_and_new_names():
    """The held-out set is separate from the tuning set (no shared names) and has at least one clean snippet."""
    assert len(HELDOUT) >= 5 and any(not c["expect"] for c in HELDOUT)
    assert not {c["name"] for c in HELDOUT} & {c["name"] for c in load_cases()}


@pytest.mark.parametrize("case", HELDOUT, ids=lambda c: c["name"])
def test_every_heldout_snippet_compiles(case):
    """A held-out snippet that doesn't compile can't confirm anything."""
    assert compile_code(case["code"])["ok"]


LOCKBOX = load_cases(os.path.join(LOCKBOX_DIR, "snippets"), os.path.join(LOCKBOX_DIR, "labels.json"))


def test_lockbox_has_20_snippets_with_clean_ones_and_no_names_shared_with_other_sets():
    """The lockbox is its own set: 20 snippets, some clean, and none also in the tuning or held-out set."""
    assert len(LOCKBOX) == 20 and sum(not c["expect"] for c in LOCKBOX) >= 5
    names = {c["name"] for c in LOCKBOX}
    assert not names & {c["name"] for c in HELDOUT} and not names & {c["name"] for c in load_cases()}


@pytest.mark.parametrize("case", LOCKBOX, ids=lambda c: c["name"])
def test_every_lockbox_snippet_compiles(case):
    """A lockbox snippet is only ever compiled here, never reviewed, so the final run is blind."""
    assert compile_code(case["code"])["ok"]


def test_lockbox_unchanged_since_lock():
    """Any edit to a lockbox snippet or label after the lock commit fails here (re-locking needs a visible commit)."""
    assert lockbox_problem() == ""


def copy_lockbox(tmp_path):
    """Copy the real lockbox (with its LOCK) to tmp_path and return the copy's folder."""
    dest = tmp_path / "lockbox"
    shutil.copytree(LOCKBOX_DIR, dest)
    return str(dest)


def test_one_changed_byte_or_crlf_checkout_decides_the_lock(tmp_path):
    """A changed byte breaks the lock; the same files with CRLF line ends (a Windows checkout) don't."""
    folder = copy_lockbox(tmp_path)
    snippet = os.path.join(folder, "snippets", sorted(os.listdir(os.path.join(folder, "snippets")))[0])
    data = open(snippet, "rb").read().replace(b"\r\n", b"\n")
    open(snippet, "wb").write(data.replace(b"\n", b"\r\n"))
    assert lockbox_problem(folder) == ""
    open(snippet, "wb").write(data.replace(b"uint64_t", b"uint32_t", 1))
    assert "changed since the LOCK" in lockbox_problem(folder)


def test_missing_lock_file_is_a_clear_problem(tmp_path):
    """Without a LOCK file the lockbox can't be checked, so it isn't scored."""
    folder = copy_lockbox(tmp_path)
    os.remove(os.path.join(folder, "LOCK"))
    assert "couldn't read" in lockbox_problem(folder)


def test_lockbox_without_final_never_calls_the_model(capsys):
    """--set lockbox alone exits 1 before any review, so the set can't be peeked at by accident."""
    def ask_fn(*a, **k):
        raise AssertionError("the model was called on the lockbox")
    assert main(["--set", "lockbox", "--no-rewrites"], ask_fn=ask_fn) == 1
    assert "--final" in capsys.readouterr().out


def test_final_lockbox_run_refuses_a_broken_lock(capsys, monkeypatch):
    """--final on a lockbox whose files don't match LOCK exits 1 without reviewing anything."""
    monkeypatch.setattr(run_module, "lockbox_problem", lambda: "its files changed since the LOCK was written")
    def ask_fn(*a, **k):
        raise AssertionError("the model was called on a broken lockbox")
    assert main(["--set", "lockbox", "--final", "--no-rewrites"], ask_fn=ask_fn) == 1
    assert "refusing" in capsys.readouterr().out


def test_final_lockbox_run_saves_its_report(tmp_path, capsys, monkeypatch):
    """The one --final run writes the report to evidence/lockbox-<commit>.txt."""
    monkeypatch.setattr(run_module, "EVIDENCE_DIR", str(tmp_path))
    monkeypatch.setattr(run_module, "git_commit", lambda: "abc1234")
    monkeypatch.setattr(run_module, "evaluate_case", lambda case, *a: {
        "name": case["name"], "issues": bool(case["expect"]), "error": "", "dropped": [], "marks": [],
        "rewrite": "none", "speedup": None, "fail_kind": "", "check_message": "", "seconds": 0.0})
    assert main(["--set", "lockbox", "--final", "--no-rewrites"]) == 0
    assert (tmp_path / "lockbox-abc1234.txt").read_text(encoding="utf-8").startswith("set: lockbox")


def test_main_scores_the_heldout_set_when_asked(capsys, monkeypatch):
    """--set heldout runs the held-out snippets and says which set the numbers are for."""
    monkeypatch.setattr(providers, "OLLAMA_MODEL", providers.OLLAMA_MODEL)
    assert main(["--set", "heldout", "--no-rewrites"], ask_fn=review_answer([]), check_fn=fake_check()) == 0
    out = capsys.readouterr().out
    assert "set: heldout" in out and f"{len(HELDOUT)} snippets" in out


def test_failure_line_skips_gxx_in_function_header_to_the_real_error():
    """g++ starts with "In function ...", which says nothing; the report needs the first error: line."""
    msg = ("FAIL: the rewrite does not build: snippet.cpp: In function 'uint64_t run(...)':\n"
           "snippet.cpp:9:14: error: 'to_chars' is not a member of 'std'\n  9 |   std::to_chars(...)")
    assert failure_line(msg) == "FAIL: snippet.cpp:9:14: error: 'to_chars' is not a member of 'std'"
    assert failure_line("FAIL: different output on input n=1.") == "FAIL: different output on input n=1."


@pytest.mark.parametrize("k, n, low, high", [(48, 60, 0.6822, 0.8817), (0, 10, 0.0, 0.2775), (10, 10, 0.7225, 1.0),
                                             (13, 16, 0.5699, 0.9341)])
def test_wilson_matches_statsmodels(k, n, low, high):
    """Reference values from statsmodels proportion_confint(k, n, method="wilson"), checked once by hand."""
    assert wilson(k, n) == pytest.approx((low, high), abs=1e-4)


def test_no_trials_has_no_interval_and_the_table_says_so():
    """0 of 0 has no interval, so the report prints '-' instead of a made-up range."""
    assert wilson(0, 0) is None
    assert ratio_ci(0, 0).strip() == "-"
    assert ratio_ci(48, 60) == " 80.0% [ 68- 88]"


def test_report_prints_an_interval_for_the_all_row():
    """The ALL row carries both intervals, so a reader sees how wide 'precision 80%' really is."""
    rows = [{"name": "a", "issues": True, "error": "", "dropped": [], "marks": [("node_container", "tp", 2),
             ("missing_reserve", "fp", 3), ("expensive_division", "fn", None)], "rewrite": "none", "speedup": None,
             "fail_kind": "", "check_message": "", "seconds": 1.0}]
    all_row = next(line for line in format_report(rows, "m", False).splitlines() if line.strip().startswith("ALL"))
    assert all_row.count("[") == 2


def scored_row(name, marks):
    """Return a minimal report row holding just these marks."""
    return {"name": name, "issues": True, "error": "", "dropped": [], "marks": marks, "rewrite": "none",
            "speedup": None, "fail_kind": "", "check_message": "", "seconds": 0.0}


def test_bootstrap_is_the_same_every_run_for_the_same_rows():
    """The seed is fixed, so a rerun of the report prints the same interval."""
    rows = [scored_row(str(i), [("node_container", "tp" if i % 3 else "fp", 1)]) for i in range(12)]
    assert bootstrap_by_snippet(rows) == bootstrap_by_snippet(rows)


def test_bootstrap_is_wider_than_wilson_when_findings_cluster_by_snippet():
    """One snippet all right, one all wrong: 10/20 looks like +-20 points by Wilson, but with 2 snippets it is 0-100%."""
    rows = [scored_row("good", [("node_container", "tp", i) for i in range(10)]),
            scored_row("bad", [("node_container", "fp", i) for i in range(10)])]
    boot, w = bootstrap_by_snippet(rows)["precision"], wilson(10, 20)
    assert boot[0] < w[0] and boot[1] > w[1]


def test_bootstrap_has_no_recall_when_nothing_was_expected():
    """Only false positives: precision is 0 in every resample and recall is undefined, shown as None."""
    rows = [scored_row("c", [("node_container", "fp", 1)])]
    assert bootstrap_by_snippet(rows) == {"precision": (0.0, 0.0), "recall": None}


def test_json_rows_round_trip_with_the_set_and_model(tmp_path, capsys, monkeypatch):
    """--json saves what the report scored, so two runs can be compared mark by mark later."""
    monkeypatch.setattr(run_module, "evaluate_case", lambda case, *a: scored_row(case["name"], [("node_container", "tp", 2)]))
    path = tmp_path / "rows.json"
    assert main(["--set", "heldout", "--no-rewrites", "--json", str(path)]) == 0
    data = load_rows(path)
    assert data["set"] == "heldout" and data["model"] and len(data["rows"]) == len(HELDOUT)
    assert data["rows"][0]["marks"] == [("node_container", "tp", 2)]


def test_unwritable_json_path_is_a_clear_error(tmp_path, capsys, monkeypatch):
    """A --json path in a missing folder exits 1 with one line instead of a traceback."""
    monkeypatch.setattr(run_module, "evaluate_case", lambda case, *a: scored_row(case["name"], []))
    assert main(["--no-rewrites", "--only", "c01_clean_weighted_sum", "--json", str(tmp_path / "no" / "x.json")]) == 1
    assert "couldn't save" in capsys.readouterr().out


def test_detectors_only_refuses_the_lockbox_before_reading_it(capsys, monkeypatch):
    """--detectors-only on the lockbox exits 1 before any snippet is loaded, even with --final."""
    def load_cases(*a, **k):
        raise AssertionError("the lockbox snippets were read")
    monkeypatch.setattr(run_module, "load_cases", load_cases)
    def ask_fn(*a, **k):
        raise AssertionError("the model was called on the lockbox")
    assert main(["--set", "lockbox", "--detectors-only", "--final"], ask_fn=ask_fn) == 1
    assert "--detectors-only runs on tuning or heldout" in capsys.readouterr().out


def test_json_header_pins_the_versions(tmp_path, monkeypatch):
    """--json saves model, digest, prompt and catalog hashes, g++, commit and replay next to the rows."""
    monkeypatch.setattr(run_module, "evaluate_case", lambda case, *a: scored_row(case["name"], []))
    path = tmp_path / "rows.json"
    assert main(["--no-rewrites", "--only", "c01_clean_weighted_sum", "--json", str(path)]) == 0
    v = load_rows(path)["versions"]
    assert set(v) == {"model", "model_digest", "system_prompt_sha", "fix_system_prompt_sha", "catalog_sha", "gxx",
                      "git_commit", "replay"}
    assert v["model"] == providers.OLLAMA_MODEL and v["replay"] is False


def test_record_then_replay_scores_the_same_without_the_model(tmp_path, capsys, monkeypatch):
    """--record with fake_ask, then --replay with an ask_fn that raises: same marks, and the header says replay."""
    monkeypatch.setattr(providers, "OLLAMA_MODEL", providers.OLLAMA_MODEL)  # main sets it from --model; undo after
    def must_not_call(*args, **kwargs):
        """Replay must not reach the model."""
        raise AssertionError("replay called the model")

    tape, first, second = tmp_path / "tape", tmp_path / "a.json", tmp_path / "b.json"
    base = ["--no-rewrites", "--only", "c01_clean_weighted_sum", "--model", "fake"]
    assert main(base + ["--record", str(tape), "--json", str(first)], ask_fn=providers.fake_ask) == 0
    assert main(base + ["--replay", str(tape), "--json", str(second)], ask_fn=must_not_call) == 0
    a, b = load_rows(first), load_rows(second)
    assert [r["marks"] for r in a["rows"]] == [r["marks"] for r in b["rows"]]
    assert b["versions"]["replay"] is True and a["versions"]["replay"] is False


def test_replay_miss_is_a_scored_error_not_a_crash(tmp_path, capsys):
    """Replaying from an empty folder exits normally; the snippet's row carries the clear miss message."""
    path = tmp_path / "rows.json"
    assert main(["--no-rewrites", "--only", "c01_clean_weighted_sum", "--replay", str(tmp_path / "empty"),
                 "--json", str(path)], ask_fn=providers.fake_ask) == 0
    assert "no recorded answer" in json.dumps(load_rows(path)["rows"])
