"""Optimize mode (Day 8 loop): review, check the rewrite, feed each failure back, stop with a clear reason."""

import time

import verify
from prompts import FIX_SYSTEM_PROMPT, SYSTEM_PROMPT, build_fix_prompt, build_review_prompt
from providers import NUM_CTX, ProviderError, ollama_ask
from reviewer import MAX_ANSWER_TOKENS, estimate_tokens, review_code
from schema import FIX_SCHEMA, REVIEW_SCHEMA, squash, validate_fix, validate_review, with_original_includes

MAX_FIXES = 3  # repair requests after the review's own rewrite, so at most 4 rewrites are checked
EXTRA_SAMPLES = 3  # more rewrites to try when the review's isn't a measured win (loop round 7 prototype: 4 of 6 gained a PASS)
SAMPLE_TEMPERATURE = 0.7  # enough variety that the samples differ; each has its own seed, so runs repeat


def failure_of(result):
    """Return (kind, text) of what was wrong with a checked rewrite, or ("", "") if it is a PASS and not measurably slower."""
    if result["verdict"] != "PASS":
        return result["message"], result["message"]  # FAIL messages are deterministic: same bug, same text
    if result["speedup"] is not None and result["speedup"] < 1 / verify.NOISE_BAND:
        return "slower", (f"The rewrite gives the same output but is slower: {1 / result['speedup']:.2f}x the "
                          f"original's time ({result['original_ns'] / 1e6:.3f} ms original, "
                          f"{result['rewrite_ns'] / 1e6:.3f} ms rewrite).")  # times vary, so the kind is "slower"
    return "", ""


def is_win(result):
    """Return True if a checked rewrite is correct and measurably faster (beyond the noise band)."""
    return result["verdict"] == "PASS" and (result.get("speedup") or 0) > 1 and not result.get("within_noise", False)


def rank(result):
    """Order checked rewrites: FAIL < PASS (ties broken by speed-up), so max() picks the best."""
    return (result["verdict"] == "PASS", result.get("speedup") or 0.0)


def sample_rewrites(code, count, ask_fn):
    """Ask the review prompt count more times at SAMPLE_TEMPERATURE (seeds 1..count); return the usable rewrites."""
    rewrites = []
    for seed in range(1, count + 1):
        try:
            answer = ask_fn(build_review_prompt(code), system=SYSTEM_PROMPT, temperature=SAMPLE_TEMPERATURE,
                            max_tokens=MAX_ANSWER_TOKENS, schema=REVIEW_SCHEMA, seed=seed)
        except ProviderError:
            continue  # a failed sample just means one fewer to try
        review, errors = validate_review(answer["answer"], len(code.splitlines()))
        if not errors and review["status"] == "ok" and review["rewritten_code"].strip():
            rewrites.append(with_original_includes(code, review["rewritten_code"])[0])
    return rewrites


def best_of(code, rewrite, ask_fn, check_fn):
    """Check the rewrite; unless it is a win, also check EXTRA_SAMPLES sampled ones; return (rewrite, result, count checked)."""
    best = (rewrite, check_fn(code, rewrite))
    if is_win(best[1]) or best[1]["verdict"] is None:  # a win, or nothing the model can change (no g++, broken original)
        return best[0], best[1], 1
    checked = 1
    for sample in sample_rewrites(code, EXTRA_SAMPLES, ask_fn):
        if squash(sample) == squash(best[0]):
            continue
        result = check_fn(code, sample)
        checked += 1
        if result["verdict"] is not None and rank(result) > rank(best[1]):
            best = (sample, result)
        if is_win(best[1]):
            break
    return best[0], best[1], checked


def optimize(code, ask_fn=ollama_ask, check_fn=verify.check):
    """Run review -> check -> fix up to MAX_FIXES times; return the decision, reason and every round (a ProviderError ends it with STOP)."""
    start = time.perf_counter()
    out = {"decision": "STOP", "reason": "", "review": None, "rounds": [], "rewrite": None,
           "tokens_in": 0, "tokens_out": 0, "seconds": 0.0}

    def finish(decision, reason):
        """Record the decision and the total time, and return the result dict."""
        out.update(decision=decision, reason=reason, seconds=time.perf_counter() - start)
        return out

    try:
        out["review"] = review_code(code, ask_fn)
    except ProviderError as e:
        return finish("STOP", f"The review failed: {e}")
    out["tokens_in"], out["tokens_out"] = out["review"]["tokens_in"], out["review"]["tokens_out"]
    rewrite = out["review"]["review"]["rewritten_code"]
    if out["review"]["review"]["status"] != "ok" or not rewrite.strip():
        return finish("STOP", "The model returned no rewrite to check.")

    note, seen, last_failure = "the review's rewrite", set(), None
    if out["review"]["includes_added"]:  # review_code already put them back; say so in round 1 like the fixes do
        note += f" ({len(out['review']['includes_added'])} #include put back from the original)"
    rewrite, first, checked = best_of(code, rewrite, ask_fn, check_fn)
    if checked > 1:
        note += f", best of {checked} rewrites the model wrote"
    for fix in range(MAX_FIXES + 1):
        result = first if fix == 0 else check_fn(code, rewrite)
        kind, failure = failure_of(result)
        out["rounds"].append({"rewrite": rewrite, "note": note, "check": result, "failure": failure})
        if result["verdict"] is None:  # no comparison happened (original broken, no g++, checker error): not the model's to fix
            return finish("STOP", result["message"])
        if not failure:
            out["rewrite"] = rewrite
            return finish("ACCEPT", result["message"])
        if squash(rewrite) in seen:
            return finish("ESCALATE", "The model sent back a rewrite it had already tried. A person should look at it.")
        if kind == last_failure:
            return finish("ESCALATE", f"The same failure twice in a row, so the feedback isn't helping: {failure}")
        if fix == MAX_FIXES:
            return finish("STOP", f"Still failing after {MAX_FIXES} fixes: {failure}")
        seen.add(squash(rewrite))
        last_failure = kind

        prompt = build_fix_prompt(code, rewrite, failure)
        if estimate_tokens(FIX_SYSTEM_PROMPT + prompt) > NUM_CTX - MAX_ANSWER_TOKENS:
            return finish("STOP", "The code and the failure are too long to send back to the model.")
        try:
            answer = ask_fn(prompt, system=FIX_SYSTEM_PROMPT, temperature=0.0, max_tokens=MAX_ANSWER_TOKENS,
                            schema=FIX_SCHEMA)
        except ProviderError as e:
            return finish("STOP", f"The model call for fix {fix + 1} failed: {e}")
        out["tokens_in"] += answer["tokens_in"]
        out["tokens_out"] += answer["tokens_out"]
        rewrite, reason, errors = validate_fix(answer["answer"])
        if errors:
            return finish("ESCALATE", f"Fix {fix + 1} wasn't a usable answer: {errors[0]}")
        rewrite, added = with_original_includes(code, rewrite)
        note = f"fix {fix + 1}: {reason}" if reason else f"fix {fix + 1}"
        if added:
            note += f" ({len(added)} #include put back from the original)"
    # not reached: the last pass of the loop (fix == MAX_FIXES) always returns


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # model text may hold characters cp1252 can't print
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/map_orderbook.cpp"
    try:
        with open(path, encoding="utf-8") as f:
            source = f.read()
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"Error: couldn't read {path}: {e}")
    r = optimize(source)
    for n, rnd in enumerate(r["rounds"], start=1):
        print(f"round {n} ({rnd['note']}):\n   {rnd['failure'] or rnd['check']['message']}")
    print(f"{r['decision']}: {r['reason']}")
    if r["rewrite"]:
        speedup = r["rounds"][-1]["check"]["speedup"]
        print(f"speed-up: {speedup:.2f}x" if speedup else "speed-up: not claimed (too fast to time)")
        print("accepted rewrite:\n" + r["rewrite"])
    print(f"{r['seconds']:.1f} s, {r['tokens_in']} in / {r['tokens_out']} out tokens")
