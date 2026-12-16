"""The JSON shape of a review, sent to Ollama as a schema and checked again in Python."""

import json

IMPACTS = ["high", "medium", "low"]
STATUSES = ["ok", "not_cpp"]
FINDING_KEYS = ["pattern_id", "line", "problem", "fix", "expected_impact"]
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
                "properties": {
                    "pattern_id": {"type": "string"},
                    "line": {"type": "integer"},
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
        if f["expected_impact"] not in IMPACTS:
            errors.append(f"Finding {n}: expected_impact must be one of {IMPACTS}.")
        if not all(isinstance(f[k], str) and f[k].strip() for k in ["pattern_id", "problem", "fix"]):
            errors.append(f"Finding {n}: pattern_id, problem and fix must be non-empty text.")

    if status == "ok" and "".join(SIGNATURE.split()) not in "".join(code.split()):  # ignore all spacing
        errors.append(f"rewritten_code must keep the exact signature: {SIGNATURE}")

    return data, errors
