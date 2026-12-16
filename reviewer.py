"""Service layer: build the prompt, ask the model, validate the JSON, retry once if it is wrong."""

import json

from detectors import as_findings, detect
from prompts import RETRY_PROMPT, SYSTEM_PROMPT, VERIFY_SYSTEM_PROMPT, build_review_prompt, build_verify_prompt
from providers import NUM_CTX, ProviderError, ollama_ask
from schema import CATALOG, REVIEW_SCHEMA, VERIFY_SCHEMA, gate_failure, is_grounded, validate_review, with_original_includes

MAX_TRIES = 2  # first answer + one retry
MAX_ANSWER_TOKENS = 3000
RETRY_MARGIN_TOKENS = 500  # the retry prompt adds the error list
CHARS_PER_TOKEN = 3  # rough and on the safe side for C++ (real tokenisers give about 3-4)


def estimate_tokens(text):
    """Roughly estimate how many tokens a text uses, rounding up to stay safe."""
    return len(text) // CHARS_PER_TOKEN + 1


def drop_reason(finding, code):
    """Return why a finding is dropped (its quote isn't on the cited line, or its pattern's keywords aren't there), or ""."""
    if not is_grounded(finding, code):
        return "its quoted evidence isn't on that line"
    failure = gate_failure(finding, code)
    return f"keyword gate: {failure}" if failure else ""


def detector_findings(code, model_findings):
    """Return the detectors' findings that the model didn't already report (same pattern within one line)."""
    return [f for f in as_findings(detect(code))
            if not any(m["pattern_id"] == f["pattern_id"] and abs(m["line"] - f["line"]) <= 1 for m in model_findings)]


PATTERNS = {p["id"]: p for p in CATALOG}
VERIFY_MAX_TOKENS = 200  # a one-sentence reason and yes/no


def backed_by(finding, others):
    """Return True if another finding names the same pattern within one line of this one."""
    return any(o["pattern_id"] == finding["pattern_id"] and abs(o["line"] - finding["line"]) <= 1 for o in others)


def second_look(code, finding, ask_fn):
    """Ask the model about this one finding alone; return a drop reason if it says no, else "" (also if the call fails)."""
    try:
        result = ask_fn(build_verify_prompt(code, finding, PATTERNS[finding["pattern_id"]]), system=VERIFY_SYSTEM_PROMPT,
                        temperature=0.0, max_tokens=VERIFY_MAX_TOKENS, schema=VERIFY_SCHEMA)
        answer = json.loads(result["answer"])
        verdict, why = answer["answer"], str(answer.get("reason", ""))
    except (ProviderError, ValueError, KeyError, TypeError):
        return ""  # can't check it, so keep it: a failed second look must not hide a finding
    return f"second look: the model said no ({why.strip()[:160]})" if verdict == "no" else ""


def review_code(code, ask_fn=ollama_ask):
    """Review C++ code and return the validated review plus usage info; raise ProviderError on failure."""
    if not code or not code.strip():
        raise ProviderError("Paste a C++ function first.")

    prompt = build_review_prompt(code)
    # Ollama silently cuts prompts that don't fit, so refuse long code instead of reviewing half of it.
    budget = NUM_CTX - MAX_ANSWER_TOKENS - RETRY_MARGIN_TOKENS
    if estimate_tokens(SYSTEM_PROMPT + prompt) > budget:
        raise ProviderError(f"The code is too long to review in one go (about {estimate_tokens(code)} tokens). "
                            "Paste one function at a time.")
    line_count = len(code.splitlines())
    tokens_in = tokens_out = 0

    for attempt in range(1, MAX_TRIES + 1):
        result = ask_fn(prompt, system=SYSTEM_PROMPT, temperature=0.0, max_tokens=MAX_ANSWER_TOKENS,
                        schema=REVIEW_SCHEMA)
        tokens_in += result["tokens_in"]
        tokens_out += result["tokens_out"]
        review, errors = validate_review(result["answer"], line_count)
        if not errors:
            kept, dropped = [], []
            for f in review["findings"]:
                reason = drop_reason(f, code)
                (dropped if reason else kept).append({**f, "dropped_because": reason} if reason else f)
            review["findings"] = kept
            if review["status"] == "ok":
                rules = detector_findings(code, [])
                for f in [f for f in kept if not backed_by(f, rules)]:  # the model alone says so: ask once more
                    reason = second_look(code, f, ask_fn)
                    if reason:
                        kept.remove(f)
                        dropped.append({**f, "dropped_because": reason})
                review["findings"] = kept + [r for r in rules if not backed_by(r, kept)]
            added = []
            if review["status"] == "ok" and review["rewritten_code"].strip():
                # The 7B model often drops #include <vector>; that's a packaging slip, not the fix being wrong.
                review["rewritten_code"], added = with_original_includes(code, review["rewritten_code"])
            return {"review": review, "dropped": dropped, "includes_added": added, "model": result["model"], "attempts": attempt,
                    "tokens_in": tokens_in, "tokens_out": tokens_out}
        if result["finish"] == "length":
            errors.append("The answer was cut off: keep it shorter.")
        # Feed the problems back so the second try can fix them (Day 1/2 check-and-retry).
        # Only the errors, not the previous answer: echoing up to 3000 tokens back could overflow num_ctx.
        prompt = build_review_prompt(code) + "\n\n" + RETRY_PROMPT.format(errors="\n".join(f"- {e}" for e in errors))

    raise ProviderError(f"The model's answer was still invalid after {MAX_TRIES} tries: {errors[0]}")


if __name__ == "__main__":
    import sys
    import time

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # model text may hold characters like → that cp1252 can't print
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/map_orderbook.cpp"
    try:
        with open(path, encoding="utf-8") as f:
            source = f.read()
        start = time.perf_counter()
        out = review_code(source)
        seconds = time.perf_counter() - start
        r = out["review"]
        print(f"{path}: status={r['status']}, {len(r['findings'])} findings, attempts={out['attempts']}, "
              f"{out['tokens_in']} in / {out['tokens_out']} out tokens, {seconds:.1f} s, {out['model']}")
        print("message:", r["message"])
        for f in r["findings"]:
            print(f"  line {f['line']:>3} [{f['expected_impact']:<6}] {f['pattern_id']}: `{f['evidence']}` {f['problem']}")
        for f in out["dropped"]:
            print(f"  DROPPED line {f['line']} {f['pattern_id']}: `{f['evidence']}` ({f['dropped_because']})")
    except UnicodeDecodeError:
        print(f"Error: {path} isn't UTF-8 text. Save it as UTF-8 and try again.")
    except (OSError, ProviderError) as e:
        print("Error:", e)
