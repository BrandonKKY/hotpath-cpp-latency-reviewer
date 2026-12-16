"""Offline tests for schema validation and the retry in review_code (no model calls)."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from providers import ProviderError, fake_ask  # noqa: E402
from reviewer import review_code  # noqa: E402
from schema import validate_review  # noqa: E402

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


def test_not_cpp_needs_no_rewrite():
    """A not_cpp answer with empty findings and no code is valid."""
    answer = json.dumps({"status": "not_cpp", "message": "Paste C++ code.", "findings": [], "rewritten_code": ""})
    _, errors = validate_review(answer, code_line_count=1)
    assert errors == []
