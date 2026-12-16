"""Service layer: build the prompt, ask the model, validate the JSON, retry once if it is wrong."""

from prompts import RETRY_PROMPT, SYSTEM_PROMPT, build_review_prompt
from providers import NUM_CTX, ProviderError, ollama_ask
from schema import REVIEW_SCHEMA, is_grounded, validate_review

MAX_TRIES = 2  # first answer + one retry
MAX_ANSWER_TOKENS = 3000
RETRY_MARGIN_TOKENS = 500  # the retry prompt adds the error list
CHARS_PER_TOKEN = 3  # rough and on the safe side for C++ (real tokenisers give about 3-4)


def estimate_tokens(text):
    """Roughly estimate how many tokens a text uses, rounding up to stay safe."""
    return len(text) // CHARS_PER_TOKEN + 1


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
            # Grounding check: drop findings whose quoted evidence isn't really on the cited line.
            dropped = [f for f in review["findings"] if not is_grounded(f, code)]
            review["findings"] = [f for f in review["findings"] if is_grounded(f, code)]
            return {"review": review, "dropped": dropped, "model": result["model"], "attempts": attempt,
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
            print(f"  DROPPED (evidence not on line {f['line']}): {f['pattern_id']}: `{f['evidence']}`")
    except UnicodeDecodeError:
        print(f"Error: {path} isn't UTF-8 text. Save it as UTF-8 and try again.")
    except (OSError, ProviderError) as e:
        print("Error:", e)
