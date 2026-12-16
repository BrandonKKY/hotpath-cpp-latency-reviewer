"""The JSON shape of a review, sent to Ollama as a schema and checked again in Python."""

import json
import os
import re

CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog.json")


def load_catalog(path=CATALOG_PATH):
    """Read the approved pattern catalog and return its entries; exit with one clear line if it's broken."""
    try:
        with open(path, encoding="utf-8") as f:
            patterns = json.load(f)["patterns"]
        [p["id"] for p in patterns]  # every entry needs an id
        return patterns
    except (OSError, ValueError, KeyError, TypeError) as e:  # missing file, bad JSON, missing keys
        # SystemExit prints the message without a traceback; nothing works without the catalog.
        raise SystemExit(f"catalog.json is missing or invalid ({type(e).__name__}: {e}). Restore it from git.") from e


CATALOG = load_catalog()
CATALOG_IDS = [p["id"] for p in CATALOG]  # the only pattern ids a finding may use (Day 3 approved list)

IMPACTS = ["high", "medium", "low"]
STATUSES = ["ok", "not_cpp"]
FINDING_KEYS = ["line", "evidence", "pattern_id", "problem", "fix", "expected_impact"]
SIGNATURE = "uint64_t run(const std::vector<uint64_t>& input)"

# JSON Schema passed to Ollama's "format" field so the model can only produce this shape.
# Order matters: the model writes fields in this order, so findings come before the summary
# message (otherwise it writes "the code is already efficient" first and then agrees with itself).
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": STATUSES},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {  # line and evidence first: look at the code before picking an id
                    "line": {"type": "integer"},
                    "evidence": {"type": "string"},
                    "pattern_id": {"type": "string", "enum": CATALOG_IDS},
                    "problem": {"type": "string"},
                    "fix": {"type": "string"},
                    "expected_impact": {"type": "string", "enum": IMPACTS},
                },
                "required": FINDING_KEYS,
            },
        },
        "rewritten_code": {"type": "string"},
        "message": {"type": "string"},
    },
    "required": ["status", "findings", "rewritten_code", "message"],
}


def validate_review(text, code_line_count):
    """Parse the model's text and return (review dict, list of problems); an empty list means valid."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return None, [f"The answer is not valid JSON ({e.msg})."]
    if not isinstance(data, dict):
        return None, ["The answer must be a JSON object."]

    errors = []
    status = data.get("status")
    if status not in STATUSES:
        errors.append(f"status must be one of {STATUSES}.")
    if not isinstance(data.get("message"), str):
        errors.append("message must be a string.")
    findings = data.get("findings")
    if not isinstance(findings, list):
        errors.append("findings must be a list.")
        findings = []
    code = data.get("rewritten_code")
    if not isinstance(code, str):
        errors.append("rewritten_code must be a string.")
        code = ""

    for n, f in enumerate(findings, start=1):
        if not isinstance(f, dict):
            errors.append(f"Finding {n} must be an object.")
            continue
        missing = [k for k in FINDING_KEYS if k not in f]
        if missing:
            errors.append(f"Finding {n} is missing {missing}.")
            continue
        if not isinstance(f["line"], int) or not 1 <= f["line"] <= code_line_count:
            errors.append(f"Finding {n}: line must be a number from 1 to {code_line_count}.")
        if f["pattern_id"] not in CATALOG_IDS:
            errors.append(f"Finding {n}: pattern_id '{f['pattern_id']}' is not in the approved catalog.")
        if f["expected_impact"] not in IMPACTS:
            errors.append(f"Finding {n}: expected_impact must be one of {IMPACTS}.")
        if not all(isinstance(f[k], str) and f[k].strip() for k in ["evidence", "pattern_id", "problem", "fix"]):
            errors.append(f"Finding {n}: evidence, pattern_id, problem and fix must be non-empty text.")

    if status == "ok" and squash(SIGNATURE) not in squash(code):  # ignore all spacing
        errors.append(f"rewritten_code must keep the exact signature: {SIGNATURE}")

    return data, errors


FIX_SCHEMA = {  # the optimize loop's repair answer: only a new rewrite and why
    "type": "object",
    "properties": {"rewritten_code": {"type": "string"}, "reason": {"type": "string"}},
    "required": ["rewritten_code", "reason"],
}


def validate_fix(text):
    """Parse a repair answer and return (rewritten code, reason, list of problems); an empty list means valid."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return "", "", [f"The answer is not valid JSON ({e.msg})."]
    if not isinstance(data, dict):
        return "", "", ["The answer must be a JSON object."]
    code, reason = data.get("rewritten_code"), data.get("reason")
    errors = []
    if not isinstance(code, str) or not code.strip():
        errors.append("rewritten_code must be non-empty text.")
        code = ""
    elif squash(SIGNATURE) not in squash(code):
        errors.append(f"rewritten_code must keep the exact signature: {SIGNATURE}")
    if not isinstance(reason, str):
        reason = ""
    return code, reason, errors


def squash(text):
    """Remove all whitespace so code compares equal however it is spaced."""
    return "".join(text.split())


MIN_EVIDENCE_CHARS = 6  # quotes like "for", "{" or "return" match almost anything


def is_grounded(finding, code):
    """Return True if the finding's evidence text really appears on its cited line (or one line either side)."""
    # The prompt shows lines as "  9 | code"; drop a copied "9 |" prefix from each quoted line.
    quoted = "\n".join(re.sub(r"^\s*\d+\s*\|", "", part) for part in finding["evidence"].splitlines())
    evidence = squash(quoted)
    if len(evidence) < MIN_EVIDENCE_CHARS:
        return False
    lines = code.splitlines()
    nearby = lines[max(finding["line"] - 2, 0): finding["line"] + 1]
    # Check each nearby line, and all of them joined, so a quote that spans two lines still matches.
    return any(evidence in squash(line) for line in nearby) or evidence in squash("".join(nearby))
