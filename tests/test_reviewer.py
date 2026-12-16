"""Offline tests for schema validation and the retry in review_code (no model calls)."""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from prompts import VERIFY_SYSTEM_PROMPT, build_review_prompt  # noqa: E402
from providers import ProviderError, fake_ask  # noqa: E402
from reviewer import review_code  # noqa: E402
from schema import (CATALOG, CATALOG_IDS, GATES, REVIEW_SCHEMA, gate_failure, is_grounded, load_catalog,  # noqa: E402
                    validate_review, with_original_includes)
from verify import compile_code  # noqa: E402
from evals.run import load_cases  # noqa: E402

CODE = "uint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n"


def scripted_ask(*answers):
    """Return an ask function that replies with the given answers in order and records each prompt."""
    calls = []

    def ask(prompt, **kwargs):
        """Reply with the next scripted answer; a second-look question gets "yes" and is recorded apart."""
        if kwargs.get("system") == VERIFY_SYSTEM_PROMPT:
            ask.second_looks.append(prompt)
            return {"answer": json.dumps({"reason": "r", "answer": "yes"}), "finish": "stop", "model": "scripted",
                    "tokens_in": 1, "tokens_out": 1}
        calls.append(prompt)
        return {"answer": answers[len(calls) - 1], "finish": "stop", "model": "scripted",
                "tokens_in": 1, "tokens_out": 1}

    ask.calls, ask.second_looks = calls, []
    return ask


def test_fake_review_is_valid():
    """The fake provider's canned review passes validation first time."""
    out = review_code(CODE, ask_fn=fake_ask)
    assert out["attempts"] == 1
    assert out["review"]["findings"][0]["pattern_id"] == "short_circuit"


def test_invalid_json_triggers_one_retry_then_succeeds():
    """A non-JSON first answer is retried once, with the error fed back to the model."""
    good = fake_ask("x", json_mode=True)["answer"]
    ask = scripted_ask("not json at all", good)
    out = review_code(CODE, ask_fn=ask)
    assert out["attempts"] == 2
    assert "not valid JSON" in ask.calls[1]


def test_retry_prompt_does_not_echo_previous_answer():
    """The retry sends only the errors, so a long bad answer can't overflow the context window."""
    good = fake_ask("x", json_mode=True)["answer"]
    ask = scripted_ask("UNIQUE_BAD_ANSWER " * 500, good)
    review_code(CODE, ask_fn=ask)
    assert "UNIQUE_BAD_ANSWER" not in ask.calls[1]
    assert "rejected for these reasons" in ask.calls[1]


def test_signature_check_ignores_spacing():
    """A rewrite that only spaces the signature differently is accepted."""
    review = json.loads(fake_ask("x", json_mode=True)["answer"])
    review["rewritten_code"] = "uint64_t run( const std::vector<uint64_t> &input ) { return 0; }"
    _, errors = validate_review(json.dumps(review), code_line_count=3)
    assert errors == []


def test_still_invalid_after_retry_raises_clear_error():
    """Two bad answers in a row raise ProviderError instead of crashing."""
    ask = scripted_ask("nope", "still nope")
    with pytest.raises(ProviderError, match="still invalid after 2 tries"):
        review_code(CODE, ask_fn=ask)


def test_empty_code_is_rejected_without_calling_the_model():
    """Blank input gets a clear message and no model call."""
    ask = scripted_ask()
    with pytest.raises(ProviderError, match="Paste a C\\+\\+ function"):
        review_code("   ", ask_fn=ask)
    assert ask.calls == []


def test_line_out_of_range_and_missing_signature_are_reported():
    """Validation catches a bad line number and a rewrite that drops the run() signature."""
    review = json.loads(fake_ask("x", json_mode=True)["answer"])
    review["findings"][0]["line"] = 99
    review["rewritten_code"] = "int main() {}"
    _, errors = validate_review(json.dumps(review), code_line_count=3)
    assert any("line must be" in e for e in errors)
    assert any("signature" in e for e in errors)


def test_unknown_pattern_id_is_rejected():
    """A finding whose pattern_id isn't in catalog.json is a validation error (Day 3 approved list)."""
    review = json.loads(fake_ask("x", json_mode=True)["answer"])
    review["findings"][0]["pattern_id"] = "made_up_pattern"
    _, errors = validate_review(json.dumps(review), code_line_count=3)
    assert any("not in the approved catalog" in e for e in errors)


def test_catalog_entries_are_complete_and_unique():
    """Every catalog entry has all fields, a known category and source, and a unique id."""
    fields = {"id", "name", "problem", "fix", "code_smell", "caveat", "benchmark", "category", "source"}
    categories = {"memory", "containers", "copies", "strings_io", "control_flow", "dispatch",
                  "concurrency", "numeric", "compiler"}
    assert len(CATALOG) == 30
    assert len(set(CATALOG_IDS)) == len(CATALOG_IDS)
    for p in CATALOG:
        assert fields <= set(p), p["id"]
        assert p["category"] in categories, p["id"]
        assert p["source"] in {"paper", "hotpath"}, p["id"]


def test_prompt_lists_every_approved_id_and_schema_enforces_them():
    """The review prompt shows every catalog id and the Ollama schema only allows those ids."""
    prompt = build_review_prompt(CODE)
    assert all(f"- {pid}:" in prompt for pid in CATALOG_IDS)
    enum = REVIEW_SCHEMA["properties"]["findings"]["items"]["properties"]["pattern_id"]["enum"]
    assert enum == CATALOG_IDS


def test_every_pattern_has_a_knowledge_note():
    """Each catalog id has a knowledge/NN_<id>.md note for RAG and /explain."""
    notes = os.listdir(os.path.join(ROOT, "knowledge"))
    for pid in CATALOG_IDS:
        assert any(n.endswith(f"_{pid}.md") for n in notes), pid


def test_broken_catalog_exits_with_clear_message(tmp_path):
    """A missing or malformed catalog.json gives one readable line, not a traceback."""
    bad = tmp_path / "catalog.json"
    bad.write_text('{"patterns": [ {"id": "x"}, ]}', encoding="utf-8")  # trailing comma
    for path in [bad, tmp_path / "missing.json"]:
        with pytest.raises(SystemExit, match="catalog.json is missing or invalid"):
            load_catalog(path)


GROUND_CODE = "uint64_t run(const std::vector<uint64_t>& input) {\n  std::map<uint64_t,\n           uint64_t> book;\n  for (auto v : input) book[v]++;\n  return book.size();\n}\n"


def finding(line, evidence):
    """Build a minimal finding for grounding tests."""
    return {"line": line, "evidence": evidence}


def test_grounding_rejects_too_short_evidence():
    """Quotes like 'for' or '{' match almost any line, so they don't count as evidence."""
    assert not is_grounded(finding(4, "for"), GROUND_CODE)
    assert not is_grounded(finding(1, "{"), GROUND_CODE)
    assert is_grounded(finding(4, "book[v]++;"), GROUND_CODE)


def test_grounding_ignores_copied_line_number_prefix():
    """Evidence copied with the prompt's '  4 | ' prefix still matches the real line."""
    assert is_grounded(finding(4, "  4 | for (auto v : input) book[v]++;"), GROUND_CODE)


def test_grounding_accepts_evidence_spanning_two_lines():
    """A quote that covers a declaration split over two lines is kept."""
    assert is_grounded(finding(2, "std::map<uint64_t,\n           uint64_t> book;"), GROUND_CODE)


def test_grounding_rejects_text_not_in_the_code():
    """Evidence that isn't in the code near the cited line is dropped."""
    assert not is_grounded(finding(4, "std::shared_ptr<Order> p"), GROUND_CODE)
    assert not is_grounded(finding(1, "book[v]++;"), GROUND_CODE)  # real text, but 3 lines away


def test_too_long_code_is_rejected_without_calling_the_model():
    """Code that would overflow the context window gets a clear message instead of a cut-off review."""
    ask = scripted_ask()
    huge = CODE + "// filler line to make the snippet far too long\n" * 2000
    with pytest.raises(ProviderError, match="too long"):
        review_code(huge, ask_fn=ask)
    assert ask.calls == []


def test_not_cpp_needs_no_rewrite():
    """A not_cpp answer with empty findings and no code is valid."""
    answer = json.dumps({"status": "not_cpp", "message": "Paste C++ code.", "findings": [], "rewritten_code": ""})
    _, errors = validate_review(answer, code_line_count=1)
    assert errors == []


GATE_CODE = ("uint64_t run(const std::vector<uint64_t>& input) {\n"   # 1
             "  std::vector<uint64_t> out;\n"                          # 2
             "  // push_back would go here\n"                          # 3
             "  for (uint64_t v : input) out.push_back(v);\n"          # 4
             "  return out.size();\n"                                  # 5
             "}\n")


def gated(pattern_id, line):
    """Return a finding with only the fields the keyword gate reads."""
    return {"pattern_id": pattern_id, "line": line}


def test_near_gate_keeps_a_finding_with_its_keyword_on_or_next_to_the_line():
    """missing_reserve at the push_back line, or one line away, passes."""
    assert gate_failure(gated("missing_reserve", 4), GATE_CODE) == ""
    assert gate_failure(gated("missing_reserve", 5), GATE_CODE) == ""


def test_near_gate_drops_a_finding_without_its_keyword_and_says_which():
    """missing_reserve on line 2: the only push_back nearby is in a comment (line 3), which doesn't count."""
    assert gate_failure(gated("missing_reserve", 2), GATE_CODE) == "none of push_back, emplace_back, emplace(, insert( " \
                                                                  "on or next to line 2"


def test_anywhere_gate_checks_the_whole_code():
    """shared_ptr_copy needs a shared_ptr somewhere: `for (auto p : ptrs)` doesn't name the type on its line."""
    with_ptr = GATE_CODE.replace("std::vector<uint64_t> out;", "std::vector<std::shared_ptr<int>> out;")
    assert gate_failure(gated("shared_ptr_copy", 4), with_ptr) == ""
    assert "anywhere in the code" in gate_failure(gated("shared_ptr_copy", 4), GATE_CODE)


def test_pattern_without_a_gate_is_never_dropped_by_it():
    """Patterns like branch_reduction have no reliable keyword, so the gate leaves them alone."""
    assert "branch_reduction" not in GATES
    assert gate_failure(gated("branch_reduction", 2), GATE_CODE) == ""


@pytest.mark.parametrize("gate", [{"near": []}, {"near": "push_back"}, {"close": ["x"]},
                                  {"near": ["x"], "anywhere": ["y"]}, {"near": [""]}])
def test_malformed_gate_stops_with_a_clear_message(tmp_path, gate):
    """A typo in a gate would silently drop or keep findings, so loading the catalog refuses it."""
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({"patterns": [{"id": "x", "gate": gate}]}), encoding="utf-8")
    with pytest.raises(SystemExit, match="gate"):
        load_catalog(str(path))


def test_gate_keeps_every_labelled_issue_in_the_eval_set():
    """A finding on exactly the line of a labelled issue must pass its gate, or the gate would cost recall."""
    misses = [f"{case['name']} {pid}@{line}: {gate_failure(gated(pid, line), case['code'])}"
              for case in load_cases() for pid, lines in case["expect"].items() for line in lines
              if gate_failure(gated(pid, line), case["code"])]
    assert misses == []


def test_review_drops_a_gated_finding_and_says_why():
    """End to end: a grounded quote with the wrong pattern for that line is dropped with the gate's reason."""
    bad = {"line": 2, "evidence": "std::vector<uint64_t> out;", "pattern_id": "missing_reserve", "problem": "p",
           "fix": "f", "expected_impact": "low"}
    answer = json.dumps({"status": "ok", "findings": [bad], "message": "m",
                         "rewritten_code": "uint64_t run(const std::vector<uint64_t>& input) { return 0; }"})
    out = review_code(GATE_CODE, ask_fn=scripted_ask(answer))
    assert [f for f in out["review"]["findings"] if f.get("source") != "detector"] == []  # the model's is gone
    assert out["dropped"][0]["dropped_because"].startswith("keyword gate: none of push_back")


ORIGINAL = "#include <cstdint>\n#include <vector>\n\n" + CODE


def test_dropped_include_is_put_back_after_the_rewrites_own_includes():
    """The 7B model's most common FAIL (3 of 6 in the evals): the rewrite lost #include <vector>."""
    code, added = with_original_includes(ORIGINAL, "#include <cstdint>\n" + CODE)
    assert added == ["#include <vector>"] and code == "#include <cstdint>\n#include <vector>\n" + CODE


def test_put_back_goes_below_a_leading_define_so_the_macro_still_applies():
    """#define NDEBUG or _USE_MATH_DEFINES must stay above every header, including the added one."""
    code, _ = with_original_includes(ORIGINAL, "#define _USE_MATH_DEFINES\n#include <cstdint>\n\n" + CODE)
    assert code.splitlines()[:3] == ["#define _USE_MATH_DEFINES", "#include <cstdint>", "#include <vector>"]


@pytest.mark.parametrize("hidden", [
    "#ifdef _MSC_VER\n#include <windows.h>\n#endif\n",   # conditional: may not apply on this compiler
    "#if 0\n#  include <windows.h>\n#endif\n",           # switched off
    "/* old version:\n#include <windows.h>\n*/\n"])     # inside a block comment
def test_conditional_or_commented_includes_are_not_put_back(hidden):
    """Only includes that always take effect are copied: windows.h would add min/max macros the rewrite never had."""
    original = "#include <cstdint>\n" + hidden + "#include <vector>\n" + CODE
    _, added = with_original_includes(original, "#include <cstdint>\n" + CODE)
    assert added == ["#include <vector>"]


def test_includes_already_there_are_not_duplicated_whatever_the_spacing():
    """#include<vector> and #include <vector> are the same header."""
    rewrite = "#include<cstdint>\n#  include <vector>\n" + CODE
    assert with_original_includes(ORIGINAL, rewrite) == (rewrite, [])


def test_fixed_rewrite_really_compiles():
    """Real g++: the exact eval failure ('vector' does not name a template type) is gone once the include is back."""
    rewrite = "#include <cstdint>\n" + CODE
    assert not compile_code(rewrite)["ok"]
    assert compile_code(with_original_includes(ORIGINAL, rewrite)[0])["ok"]


def test_review_puts_back_dropped_includes_and_reports_them():
    """End to end through review_code: the returned rewrite compiles and includes_added names what was added."""
    answer = json.dumps({"status": "ok", "findings": [], "message": "m", "rewritten_code": "#include <cstdint>\n" + CODE})
    out = review_code(ORIGINAL, ask_fn=scripted_ask(answer))
    assert out["includes_added"] == ["#include <vector>"]
    assert out["review"]["rewritten_code"].startswith("#include <cstdint>\n#include <vector>\n")


def test_not_cpp_review_gets_no_put_back():
    """A not_cpp answer is never checked, so its rewritten_code is left exactly as the model sent it."""
    answer = json.dumps({"status": "not_cpp", "findings": [], "message": "Paste C++.", "rewritten_code": "x"})
    out = review_code(ORIGINAL, ask_fn=scripted_ask(answer))
    assert out["includes_added"] == [] and out["review"]["rewritten_code"] == "x"


SECOND_CODE = ("#include <cstdint>\n#include <map>\n#include <vector>\n"
               "uint64_t run(const std::vector<uint64_t>& input) {\n"   # 4
               "  std::map<uint64_t, uint64_t> book;\n"                 # 5  node_container: a detector backs it
               "  for (auto v : input) book[v % 64] += v;\n"            # 6
               "  return book.size();\n}\n")
SECOND_REVIEW = json.dumps({"status": "ok", "message": "m", "rewritten_code": SECOND_CODE, "findings": [
    {"line": 5, "evidence": "std::map<uint64_t, uint64_t> book;", "pattern_id": "node_container", "problem": "p",
     "fix": "f", "expected_impact": "high"},
    {"line": 7, "evidence": "return book.size();", "pattern_id": "redundant_work_in_loop", "problem": "p",
     "fix": "f", "expected_impact": "low"}]})


def second_look_ask(reply):
    """Answer the review with SECOND_REVIEW and every second look with reply (a dict, or an exception to raise)."""
    def ask(prompt, **kwargs):
        """Scripted model: the review, then second looks."""
        if kwargs.get("system") != VERIFY_SYSTEM_PROMPT:
            return {"answer": SECOND_REVIEW, "finish": "stop", "model": "s", "tokens_in": 1, "tokens_out": 1}
        ask.second_looks.append(prompt)
        if isinstance(reply, Exception):
            raise reply
        return {"answer": reply if isinstance(reply, str) else json.dumps(reply), "finish": "stop", "model": "s",
                "tokens_in": 1, "tokens_out": 1}
    ask.second_looks = []
    return ask


def test_model_only_finding_is_dropped_when_the_second_look_says_no():
    """redundant_work_in_loop on line 7 has no detector behind it; the model says no when asked alone: dropped."""
    ask = second_look_ask({"reason": "the return runs once", "answer": "no"})
    out = review_code(SECOND_CODE, ask_fn=ask)
    assert "redundant_work_in_loop" not in [f["pattern_id"] for f in out["review"]["findings"]]
    assert out["dropped"][0]["dropped_because"] == "second look: the model said no (the return runs once)"


def test_finding_a_detector_backs_gets_no_second_look():
    """Only the model-only finding (line 7) is asked about; node_container on line 5 is backed by a rule."""
    ask = second_look_ask({"reason": "r", "answer": "yes"})
    out = review_code(SECOND_CODE, ask_fn=ask)
    assert len(ask.second_looks) == 1 and "line 7" in ask.second_looks[0]
    assert {"node_container", "redundant_work_in_loop"} <= {f["pattern_id"] for f in out["review"]["findings"]}


@pytest.mark.parametrize("reply", [ProviderError("down"), "not json", {"answer": "maybe"}])
def test_failed_or_unclear_second_look_keeps_the_finding(reply):
    """A second look that can't answer must not hide a finding."""
    out = review_code(SECOND_CODE, ask_fn=second_look_ask(reply))
    assert "redundant_work_in_loop" in [f["pattern_id"] for f in out["review"]["findings"]]
