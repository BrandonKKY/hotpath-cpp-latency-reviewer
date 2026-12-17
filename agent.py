"""Optimize mode (Day 8 loop): review, check the rewrite, feed each failure back, stop with a clear reason."""

import time

import cassettes
import verify
from prompts import FIX_SYSTEM_PROMPT, SYSTEM_PROMPT, build_fix_prompt, build_review_prompt
from providers import NUM_CTX, ProviderError, ollama_ask
from reviewer import MAX_ANSWER_TOKENS, estimate_tokens, review_code
from schema import FIX_SCHEMA, REVIEW_SCHEMA, squash, validate_fix, validate_review, with_original_includes

MAX_FIXES = 3  # repair requests after the review's own rewrite, so at most 4 rewrites are checked
EXTRA_SAMPLES = 3  # more rewrites to try when the review's isn't a measured win (correct and faster)
SAMPLE_TEMPERATURE = 0.7  # enough variety that the samples differ; each has its own seed, so runs repeat
# HOTPATH_REPLAY=DIR / HOTPATH_RECORD=DIR (read once, here): answer from / save to cassettes; unset = the model as is.
ASK_FN, TAPE_MODE, TAPE_DIR = cassettes.from_env(ollama_ask)
REPLAY_DIR = TAPE_DIR if TAPE_MODE == "replay" else ""  # what traces pin as "replay"


def failure_of(result):
    """Return (kind, text) of what was wrong with a checked rewrite, or ("", "") if it is a PASS and not measurably slower."""
    if result["verdict"] != "PASS":
        return result["message"], result["message"]  # FAIL messages are deterministic: same bug, same text
    if result.get("direction") == "slower":  # every rewrite run was slower than every original run
        return "slower", (f"The rewrite gives the same output but is slower: {1 / result['speedup']:.2f}x the "
                          f"original's time ({result['original_ns'] / 1e6:.3f} ms original, "
                          f"{result['rewrite_ns'] / 1e6:.3f} ms rewrite).")  # times vary, so the kind is "slower"
    return "", ""


def is_win(result):
    """Return True if a checked rewrite is correct and measurably faster (beyond the noise band)."""
    return result["verdict"] == "PASS" and (result.get("speedup") or 0) > 1 and not result.get("within_noise", False)


def sample_rewrites(code, count, ask_fn):
    """Ask the review prompt count more times at SAMPLE_TEMPERATURE (seeds 1..count); return (usable rewrites, tokens in, tokens out)."""
    rewrites, tokens_in, tokens_out = [], 0, 0
    for seed in range(1, count + 1):
        try:
            answer = ask_fn(build_review_prompt(code), system=SYSTEM_PROMPT, temperature=SAMPLE_TEMPERATURE,
                            max_tokens=MAX_ANSWER_TOKENS, schema=REVIEW_SCHEMA, seed=seed)
        except ProviderError:
            continue  # a failed sample just means one fewer to try
        tokens_in += answer["tokens_in"]
        tokens_out += answer["tokens_out"]
        review, errors = validate_review(answer["answer"], len(code.splitlines()))
        if not errors and review["status"] == "ok" and review["rewritten_code"].strip():
            rewrites.append(with_original_includes(code, review["rewritten_code"])[0])
    return rewrites, tokens_in, tokens_out


def best_of(code, rewrite, ask_fn, check_fn):
    """Check the rewrite; unless it is a win, check up to EXTRA_SAMPLES sampled ones and switch only to a win.

    Returns {"rewrite", "result", "checked", "samples", "tokens_in", "tokens_out"}: samples is every sampled rewrite
    checked, as {"rewrite", "check"}, and the tokens are the samples' only. A sample that
    merely passes doesn't replace the review's rewrite: the review's failure, fed back, is what got map_orderbook
    to 56x (a same-speed PASS would end the loop there).
    """
    best = {"rewrite": rewrite, "result": check_fn(code, rewrite), "checked": 1, "samples": [], "tokens_in": 0,
            "tokens_out": 0}
    if is_win(best["result"]) or best["result"]["verdict"] is None:  # a win, or nothing the model can change
        return best
    samples, best["tokens_in"], best["tokens_out"] = sample_rewrites(code, EXTRA_SAMPLES, ask_fn)
    for sample in samples:
        if squash(sample) == squash(rewrite):
            continue
        sample_result = check_fn(code, sample)
        best["checked"] += 1
        best["samples"].append({"rewrite": sample, "check": sample_result})
        if is_win(sample_result):
            return {**best, "rewrite": sample, "result": sample_result}
    return best


def optimize(code, ask_fn=ASK_FN, check_fn=verify.check):
    """Run review -> check -> fix up to MAX_FIXES times; return the decision, reason and every round (a ProviderError ends it with STOP)."""
    start = time.perf_counter()
    out = {"decision": "STOP", "reason": "", "review": None, "samples": [], "rounds": [], "rewrite": None,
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

    note, last_failure = "the review's rewrite", None
    if out["review"]["includes_added"]:  # review_code already put them back; say so in round 1 like the fixes do
        note += f" ({len(out['review']['includes_added'])} #include put back from the original)"
    picked = best_of(code, rewrite, ask_fn, check_fn)
    out["tokens_in"] += picked["tokens_in"]
    out["tokens_out"] += picked["tokens_out"]
    if picked["rewrite"] != rewrite:
        note = f"sampled rewrite {picked['checked'] - 1} of {EXTRA_SAMPLES} (the review's own wasn't correct and faster)"
    rewrite, first = picked["rewrite"], picked["result"]
    out["samples"] = picked["samples"]
    seen = {squash(x["rewrite"]) for x in picked["samples"] if x["rewrite"] != rewrite}  # a fix repeating one is a repeat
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
    if TAPE_MODE:
        print(f"{TAPE_MODE}: model answers {'from' if TAPE_MODE == 'replay' else 'saved to'} {TAPE_DIR}")
    r = optimize(source)
    for n, rnd in enumerate(r["rounds"], start=1):
        print(f"round {n} ({rnd['note']}):\n   {rnd['failure'] or rnd['check']['message']}")
    print(f"{r['decision']}: {r['reason']}")
    if r["rewrite"]:
        speedup = r["rounds"][-1]["check"]["speedup"]
        print(f"speed-up: {speedup:.2f}x" if speedup else "speed-up: not claimed (too fast to time)")
        print("accepted rewrite:\n" + r["rewrite"])
    print(f"{r['seconds']:.1f} s, {r['tokens_in']} in / {r['tokens_out']} out tokens")
    from runlog import optimize_events, write_trace

    saved = write_trace(optimize_events(source, r, REPLAY_DIR))
    print(f"trace: {saved}" if saved else "trace: couldn't be saved")
