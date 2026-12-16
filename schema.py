"""The JSON shape of a review, sent to Ollama as a schema and checked again in Python."""

import json
import os
import re

CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog.json")


GATE_KINDS = ("near", "anywhere")  # tokens needed on the cited line (+-1), or anywhere in the code


def check_gate(pattern):
    """Raise ValueError if a pattern's optional gate isn't one kind with a non-empty list of token strings."""
    gate = pattern.get("gate")
    if gate is None:
        return
    if not (isinstance(gate, dict) and len(gate) == 1 and next(iter(gate)) in GATE_KINDS):
        raise ValueError(f"{pattern['id']}: gate must be {{\"near\": [...]}} or {{\"anywhere\": [...]}}")
    tokens = next(iter(gate.values()))
    if not (isinstance(tokens, list) and tokens and all(isinstance(t, str) and t for t in tokens)):
        raise ValueError(f"{pattern['id']}: gate tokens must be a non-empty list of non-empty strings")


def load_catalog(path=CATALOG_PATH):
    """Read the approved pattern catalog and return its entries; exit with one clear line if it's broken."""
    try:
        with open(path, encoding="utf-8") as f:
            patterns = json.load(f)["patterns"]
        [p["id"] for p in patterns]  # every entry needs an id
        for p in patterns:
            check_gate(p)
        return patterns
    except (OSError, ValueError, KeyError, TypeError) as e:  # missing file, bad JSON, missing keys, bad gate
        # SystemExit prints the message without a traceback; nothing works without the catalog.
        raise SystemExit(f"catalog.json is missing or invalid ({type(e).__name__}: {e}). Restore it from git.") from e


CATALOG = load_catalog()
CATALOG_IDS = [p["id"] for p in CATALOG]  # the only pattern ids a finding may use (Day 3 approved list)
GATES = {p["id"]: p["gate"] for p in CATALOG if "gate" in p}  # patterns without a gate are never dropped by it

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


INCLUDE_RE = re.compile(r"^[ \t]*#[ \t]*include[ \t]*[<\"][^>\"\n]+[>\"]", re.M)  # one #include <...> or "..." line


HEADER_DIRECTIVES = ("#define", "#undef", "#include", "#pragma")  # may sit above the put-back headers


def top_level_includes(code):
    """Return the #include lines that always take effect: not inside #if/#ifdef blocks or /* */ comments."""
    found, depth, in_comment = [], 0, False
    for line in code.splitlines():
        text = line.strip()
        if not in_comment and text.startswith("#"):
            directive = squash(text[1:])
            if directive.startswith("if"):  # #if, #ifdef, #ifndef
                depth += 1
            elif directive.startswith("endif"):
                depth = max(depth - 1, 0)
            elif depth == 0 and INCLUDE_RE.match(line):
                found.append(text)
        if in_comment:
            in_comment = "*/" not in line
        elif "/*" in code_only(line):
            in_comment = "*/" not in line[line.index("/*"):]
    return found


def insertion_line(rewrite):
    """Return the line index just after the rewrite's leading #define/#undef/#include/#pragma lines (blanks and // comments may sit among them)."""
    after = 0
    for i, line in enumerate(rewrite.splitlines()):
        text = line.strip()
        if squash(text).startswith(HEADER_DIRECTIVES):
            after = i + 1
        elif text and not text.startswith("//"):
            break
    return after


def with_original_includes(original, rewrite):
    """Put back any top-level #include of the original that the rewrite dropped; return (code, lines added)."""
    have = {squash(line) for line in INCLUDE_RE.findall(rewrite)}  # an include anywhere in the rewrite counts
    added = []
    for line in top_level_includes(original):
        if squash(line) not in have:
            added.append(line)
            have.add(squash(line))
    if not added:
        return rewrite, []
    # After a leading #define NDEBUG or _USE_MATH_DEFINES, so the macro still applies to the added headers.
    lines = rewrite.splitlines()
    at = insertion_line(rewrite)
    return "\n".join(lines[:at] + added + lines[at:]) + ("\n" if rewrite.endswith("\n") else ""), added


# Standard names a rewrite often uses without including their header (seen in the evals: strlen, strchr).
# std:: names must be written with std::, so a local variable called "array" doesn't add <array>.
HEADER_OF = {
    "<cstring>": ["strlen", "strchr", "strrchr", "strcmp", "strncmp", "strstr", "memcpy", "memmove", "memset",
                  "memcmp", "memchr"],
    "<charconv>": ["std::to_chars", "std::from_chars"],
    "<algorithm>": ["std::sort", "std::min", "std::max", "std::fill", "std::copy", "std::find", "std::count",
                    "std::nth_element", "std::partial_sort", "std::lower_bound", "std::upper_bound", "std::reverse",
                    "std::max_element", "std::min_element", "std::unique", "std::stable_sort"],
    "<numeric>": ["std::accumulate", "std::iota", "std::reduce", "std::partial_sum", "std::inner_product"],
    "<array>": ["std::array"], "<string>": ["std::string", "std::to_string", "std::stoi", "std::stoull", "std::stod"],
    "<string_view>": ["std::string_view"], "<unordered_map>": ["std::unordered_map"],
    "<unordered_set>": ["std::unordered_set"], "<map>": ["std::map"], "<set>": ["std::set"],
    "<utility>": ["std::pair", "std::move", "std::swap"], "<memory>": ["std::unique_ptr", "std::make_unique",
    "std::shared_ptr", "std::make_shared"], "<cmath>": ["std::sqrt", "std::log", "std::exp", "std::pow", "std::fabs",
    "std::floor", "std::ceil"], "<limits>": ["std::numeric_limits"], "<bit>": ["std::bit_ceil", "std::popcount",
    "std::countl_zero", "std::countr_zero", "std::has_single_bit"], "<functional>": ["std::function", "std::greater",
    "std::less"], "<optional>": ["std::optional"], "<span>": ["std::span"],
}


def name_pattern(name):
    """Regex for a use of a standard name: C names (strlen) may also be written std::strlen; never part of a longer name."""
    prefix = "" if name.startswith("std::") else "(?:std::)?"
    return rf"(?<![\w:]){prefix}{re.escape(name)}\b"


def needed_headers(code):
    """Return the #include lines for standard names the code uses (from HEADER_OF) but doesn't include."""
    text = "\n".join(code_only(line) for line in code.splitlines())
    have = {squash(line) for line in INCLUDE_RE.findall(code)}
    needed = []
    for header, names in HEADER_OF.items():
        line = f"#include {header}"
        if squash(line) not in have and any(re.search(name_pattern(n), text) for n in names):
            needed.append(line)
    return needed


def repair_includes(original, rewrite):
    """Put back the original's top-level includes and add headers for standard names the rewrite uses; return (code, lines added)."""
    code, added = with_original_includes(original, rewrite)
    extra = needed_headers(code)
    if not extra:
        return code, added
    lines = code.splitlines()
    at = insertion_line(code)
    return "\n".join(lines[:at] + extra + lines[at:]) + ("\n" if code.endswith("\n") else ""), added + extra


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


def code_only(line):
    """Drop a // comment from a line, so a token in a comment doesn't count as code."""
    return line.split("//")[0]


def gate_failure(finding, code, gates=None):
    """Return why the finding fails its pattern's keyword gate (e.g. "no push_back near line 14"), or "" if it passes."""
    gate = (GATES if gates is None else gates).get(finding["pattern_id"])
    if not gate:
        return ""
    (kind, tokens), = gate.items()
    lines = [code_only(line) for line in code.splitlines()]
    if kind == "near":
        lines = lines[max(finding["line"] - 2, 0): finding["line"] + 1]
    if any(token in line for line in lines for token in tokens):
        return ""
    where = f"on or next to line {finding['line']}" if kind == "near" else "anywhere in the code"
    shown = ", ".join(t.strip() for t in tokens[:4]) + (", ..." if len(tokens) > 4 else "")
    return f"none of {shown} {where}"
