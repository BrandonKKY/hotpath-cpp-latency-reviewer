"""Offline tests for schema validation and the retry in review_code (no model calls)."""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from prompts import build_review_prompt  # noqa: E402
from providers import ProviderError, fake_ask  # noqa: E402
from reviewer import review_code  # noqa: E402
from schema import CATALOG, CATALOG_IDS, REVIEW_SCHEMA, is_grounded, load_catalog, validate_review  # noqa: E402

CODE = "uint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n"


def scripted_ask(*answers):
    """Return an ask function that replies with the given answers in order and records each prompt."""
    calls = []

    def ask(prompt, **kwargs):
        """Reply with the next scripted answer."""
        calls.append(prompt)
        return {"answer": answers[len(calls) - 1], "finish": "stop", "model": "scripted",
                "tokens_in": 1, "tokens_out": 1}

    ask.calls = calls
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
