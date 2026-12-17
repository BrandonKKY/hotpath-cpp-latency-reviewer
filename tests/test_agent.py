"""Offline tests for the optimize loop's decisions (scripted model and scripted check, no g++ or Ollama)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent import MAX_FIXES, optimize  # noqa: E402
from prompts import FIX_SYSTEM_PROMPT, build_review_prompt  # noqa: E402
from providers import ProviderError, fake_ask  # noqa: E402

CODE = "uint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n"
SIG = "uint64_t run(const std::vector<uint64_t>& input)"


def asker(*fixes):
    """Return an ask function: the first call is fake_ask's review, then one repair answer per fix code."""
    calls = []

    def ask(prompt, **kwargs):
        """Answer the review with fake_ask, then each repair with the next scripted rewrite (no extra samples)."""
        if kwargs.get("seed", 42) != 42:
            raise ProviderError("no samples in this test")  # best_of then has only the review's rewrite
        calls.append(prompt)
        if len(calls) == 1:
            return fake_ask(prompt, **kwargs)
        code = fixes[len(calls) - 2]
        if isinstance(code, Exception):
            raise code
        return {"answer": json.dumps({"rewritten_code": code, "reason": "r"}), "finish": "stop",
                "model": "s", "tokens_in": 1, "tokens_out": 1}

    ask.calls = calls
    return ask


def result(message, speedup=None, verdict=None):
    """A check()-shaped result; the verdict comes from the message ('PASS...' is PASS) unless given."""
    if verdict is None:
        verdict = "PASS" if message.startswith("PASS") else "FAIL"
    ns = 1e6 / speedup if speedup else None
    direction = "same" if not speedup or 1 / 1.35 <= speedup <= 1.35 else "faster" if speedup > 1 else "slower"
    return {"original": {"status": "ran"}, "verdict": verdict, "message": message, "speedup": speedup,
            "original_ns": 1e6 if speedup else None, "rewrite_ns": ns, "direction": direction}


def checker(*messages):
    """Return a check function giving the scripted results in order (a str is a message, a dict a full result)."""
    def check(original, rewrite):
        """Pretend to build and run both versions."""
        item = messages[min(len(check.calls), len(messages) - 1)]
        check.calls.append(rewrite)
        return item if isinstance(item, dict) else result(item)
    check.calls = []
    return check


def test_failure_is_fed_back_and_a_passing_fix_is_accepted():
    """FAIL on the review's rewrite, the message goes into the repair prompt, the fix passes: ACCEPT."""
    ask = asker(SIG + " { return 1; }")
    r = optimize(CODE, ask, checker("FAIL: different output on input n=1", "PASS: same output"))
    assert r["decision"] == "ACCEPT" and len(r["rounds"]) == 2
    assert "different output on input n=1" in ask.calls[1]


def test_budget_runs_out_with_stop():
    """Every fix fails differently: STOP after MAX_FIXES repair requests."""
    fixes = [SIG + f" {{ return {i + 10}; }}" for i in range(MAX_FIXES)]
    r = optimize(CODE, asker(*fixes), checker(*[f"FAIL: {i}" for i in range(MAX_FIXES + 1)]))
    assert r["decision"] == "STOP" and len(r["rounds"]) == MAX_FIXES + 1


def test_repeated_rewrite_and_repeated_failure_escalate():
    """The same rewrite again, or the same failure twice, is ESCALATE (the feedback isn't helping)."""
    review_rewrite = json.loads(fake_ask("x", json_mode=True)["answer"])["rewritten_code"]
    r = optimize(CODE, asker(review_rewrite), checker("FAIL: a", "FAIL: b"))
    assert r["decision"] == "ESCALATE" and "already tried" in r["reason"]
    r = optimize(CODE, asker(SIG + " { return 7; }"), checker("FAIL: same"))
    assert r["decision"] == "ESCALATE" and "same failure" in r["reason"]


def test_model_errors_stop_without_raising():
    """A failing model call is STOP and an unusable fix is ESCALATE (Day 8 reference), never an exception."""
    r = optimize(CODE, asker(ProviderError("Ollama isn't running")), checker("FAIL: a"))
    assert r["decision"] == "STOP" and "isn't running" in r["reason"]
    r = optimize(CODE, asker("no signature here"), checker("FAIL: a"))
    assert r["decision"] == "ESCALATE" and "signature" in r["reason"]


def test_correct_but_slower_rewrite_is_sent_back_then_a_fast_one_accepted():
    """A PASS that is measurably slower isn't accepted: the model is told it is slower and tries again."""
    ask = asker(SIG + " { return 11; }")
    r = optimize(CODE, ask, checker(result("PASS: same output", speedup=0.5), result("PASS: same output", speedup=3.0)))
    assert r["decision"] == "ACCEPT" and len(r["rounds"]) == 2
    assert "slower: 2.00x" in ask.calls[1]


def test_slower_twice_with_different_times_escalates():
    """Two slower rewrites in a row are the same failure even though their measured times differ."""
    fixes = [SIG + f" {{ return {i + 20}; }}" for i in range(MAX_FIXES)]
    r = optimize(CODE, asker(*fixes), checker(result("PASS", speedup=0.5), result("PASS", speedup=0.6)))
    assert r["decision"] == "ESCALATE" and "same failure" in r["reason"] and len(r["rounds"]) == 2


def test_no_comparison_stops_without_asking_the_model():
    """No verdict (original broken, no g++, checker error) is STOP: there is nothing for the model to fix."""
    for message in ("Unexpected error while checking: OSError: disk full",
                    "Nothing to compare: the original didn't build (compile_error)."):
        ask = asker()
        r = optimize(CODE, ask, checker({**result(message), "verdict": None}))
        assert r["decision"] == "STOP" and r["reason"] == message
        assert len(ask.calls) == 1  # only the review: no fix request


def test_review_without_a_rewrite_stops():
    """A not_cpp review (no rewrite) is STOP before any check runs."""
    def not_cpp(prompt, **kwargs):
        """Answer that the code isn't C++."""
        return {"answer": json.dumps({"status": "not_cpp", "message": "Paste C++.", "findings": [],
                                      "rewritten_code": ""}), "finish": "stop", "model": "s",
                "tokens_in": 1, "tokens_out": 1}
    check = checker("PASS")
    r = optimize(CODE, not_cpp, check)
    assert r["decision"] == "STOP" and "no rewrite" in r["reason"] and check.calls == []


def test_too_long_to_send_back_stops(monkeypatch):
    """If the code plus the failure can't fit in the context window, the loop stops instead of cutting it."""
    import agent
    monkeypatch.setattr(agent, "NUM_CTX", agent.MAX_ANSWER_TOKENS + 10)
    r = optimize(CODE, asker(), checker("FAIL: a"))
    assert r["decision"] == "STOP" and "too long" in r["reason"]


def test_fix_that_drops_an_include_gets_it_back_before_the_check():
    """A repair answer without the original's #include <vector> is checked with it put back, and the round says so."""
    original = "#include <vector>\n" + CODE
    r = optimize(original, asker(SIG + " { return 1; }"), checker("FAIL: different output on input n=1",
                                                                  "PASS: same output"))
    fixed = r["rounds"][1]
    assert fixed["rewrite"].startswith("#include <vector>\n") and "1 #include put back" in fixed["note"]


def test_put_back_on_the_reviews_own_rewrite_is_noted_in_round_1():
    """fake_ask's rewrite has no #include, so round 1 says one was put back from the original."""
    r = optimize("#include <vector>\n" + CODE, asker(), checker("PASS: same output"))
    assert r["rounds"][0]["rewrite"].count("#include <vector>") == 1
    assert "1 #include put back" in r["rounds"][0]["note"]


def sampler(*rewrites):
    """Return an ask function: fake_ask's review, then each sample (seed 1, 2, ...) answers with the next rewrite."""
    def ask(prompt, **kwargs):
        """Scripted model: review first, then samples."""
        seed = kwargs.get("seed", 42)
        if seed == 42:
            return fake_ask(prompt, **kwargs)
        ask.seeds.append(seed)
        answer = {"status": "ok", "message": "m", "findings": [], "rewritten_code": rewrites[seed - 1]}
        return {"answer": json.dumps(answer), "finish": "stop", "model": "s", "tokens_in": 1000, "tokens_out": 100}
    ask.seeds = []
    return ask


def test_failing_review_rewrite_is_replaced_by_a_faster_sample():
    """The review's rewrite FAILs, sample 1 is the same speed, sample 2 is 3x faster: round 1 checks sample 2 and ACCEPTs."""
    ask = sampler(SIG + " { return 1; }", SIG + " { return 2; }", SIG + " { return 3; }")
    check = checker("FAIL: different output on input n=1", {**result("PASS: same", 1.0), "within_noise": True},
                    {**result("PASS: faster", 3.0), "within_noise": False})
    r = optimize(CODE, ask, check)
    assert r["decision"] == "ACCEPT" and "return 2;" in r["rewrite"]
    assert ask.seeds == [1, 2, 3] and len(check.calls) == 3  # sample 3 isn't checked once a win is found
    assert r["rounds"][0]["note"].startswith("sampled rewrite 2 of 3")


def test_winning_review_rewrite_asks_for_no_samples():
    """A correct and faster review rewrite is checked once and no more rewrites are requested."""
    ask = sampler()
    r = optimize(CODE, ask, checker({**result("PASS: faster", 5.0), "within_noise": False}))
    assert r["decision"] == "ACCEPT" and ask.seeds == []


def test_no_comparison_asks_for_no_samples():
    """When the checker couldn't compare (verdict None, e.g. no g++), sampling more rewrites can't help."""
    ask = sampler()
    r = optimize(CODE, ask, checker({**result("g++ not found"), "verdict": None}))
    assert r["decision"] == "STOP" and ask.seeds == []


def test_a_sample_that_only_passes_does_not_replace_a_failing_review_rewrite():
    """Same-speed PASS samples don't end the loop: the review's FAIL is fed back and the fix is a 6x win (map_orderbook's path)."""
    fix = SIG + " { return 9; }"
    calls = []

    def ask(prompt, **kwargs):
        """Review, then 3 same-speed samples, then the fix."""
        seed = kwargs.get("seed", 42)
        if seed != 42:
            answer = {"status": "ok", "message": "m", "findings": [], "rewritten_code": SIG + f" {{ return {seed}; }}"}
            return {"answer": json.dumps(answer), "finish": "stop", "model": "s", "tokens_in": 1, "tokens_out": 1}
        calls.append(prompt)
        if len(calls) == 1:
            return fake_ask(prompt, **kwargs)
        return {"answer": json.dumps({"rewritten_code": fix, "reason": "r"}), "finish": "stop", "model": "s",
                "tokens_in": 1, "tokens_out": 1}

    same = {**result("PASS: same", 1.0), "within_noise": True}
    r = optimize(CODE, ask, checker("FAIL: different output on input n=1", same, same, same,
                                    {**result("PASS: faster", 6.0), "within_noise": False}))
    assert r["decision"] == "ACCEPT" and "return 9;" in r["rewrite"] and len(r["rounds"]) == 2
    assert "different output on input n=1" in calls[1]


def test_sampled_rewrites_count_toward_the_tokens_used():
    """3 samples of 1000 in / 100 out each are added to the review's own token counts."""
    ask = sampler(SIG + " { return 1; }", SIG + " { return 2; }", SIG + " { return 3; }")
    same = {**result("PASS: same", 1.0), "within_noise": True}
    review_only = fake_ask(build_review_prompt(CODE), schema={})
    r = optimize(CODE, ask, checker(same))
    assert r["tokens_in"] == review_only["tokens_in"] + 3000 and r["tokens_out"] == review_only["tokens_out"] + 300


def test_every_checked_sample_is_recorded_and_a_fix_repeating_one_escalates():
    """Samples that lost are kept in r["samples"]; a fix identical to one of them is caught as a repeat."""
    ask_review = sampler(SIG + " { return 1; }", SIG + " { return 2; }", SIG + " { return 3; }")

    def ask(prompt, **kwargs):
        """Samples and review from sampler; the one fix repeats sample 2."""
        if kwargs.get("system") != FIX_SYSTEM_PROMPT:
            return ask_review(prompt, **kwargs)
        return {"answer": json.dumps({"rewritten_code": SIG + " { return 2; }", "reason": "r"}), "finish": "stop",
                "model": "s", "tokens_in": 1, "tokens_out": 1}

    r = optimize(CODE, ask, checker("FAIL: different output on input n=1", "FAIL: a", "FAIL: b", "FAIL: c",
                                    "FAIL: different output on input n=7"))
    assert [x["check"]["message"] for x in r["samples"]] == ["FAIL: a", "FAIL: b", "FAIL: c"]
    assert r["decision"] == "ESCALATE" and "already tried" in r["reason"]
