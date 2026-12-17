"""Cassettes: record then replay gives the same answers, every input is in the key, and replay never calls the model."""

import os

import pytest

import cassettes
from providers import ProviderError, fake_ask


def no_ollama(model):
    """Stand-in for model_digest when Ollama is off: no digest known."""
    return None


def fixed_digest(model):
    """Stand-in for model_digest when Ollama lists the model."""
    return "sha256:abc"


def must_not_call(*args, **kwargs):
    """Inner ask_fn for replay: replay must answer from the cassette, never from here."""
    raise AssertionError("replay called the model")


def counting_ask():
    """Return (ask_fn, calls): a deterministic ask_fn whose answer names the prompt and seed, and the list of its calls."""
    calls = []

    def ask(prompt, system="", temperature=0.2, max_tokens=1500, json_mode=False, schema=None, seed=42):
        """Answer with the inputs, so a wrong replay shows up as a different answer."""
        calls.append(prompt)
        return {"answer": f"{prompt}|{system}|{temperature}|{seed}", "finish": "stop", "model": "stub",
                "tokens_in": 1, "tokens_out": 2}
    return ask, calls


CALL = dict(system="sys", temperature=0.0, max_tokens=100, schema={"type": "object"}, seed=7)


def record_one(folder, digest_fn=fixed_digest):
    """Record one call of counting_ask into folder; return its reply."""
    ask, _ = counting_ask()
    return cassettes.wrap(ask, str(folder), "record", model="stub", digest_fn=digest_fn)("p", **CALL)


def replayer(folder, digest_fn=fixed_digest):
    """Return a replaying ask over folder whose inner ask_fn raises if called."""
    return cassettes.wrap(must_not_call, str(folder), "replay", model="stub", digest_fn=digest_fn)


def test_record_then_replay_gives_identical_answers(tmp_path):
    """The replayed dict is the recorded one, field for field, and the inner ask_fn is never called."""
    recorded = record_one(tmp_path)
    assert replayer(tmp_path)("p", **CALL) == recorded


def test_record_then_replay_with_fake_ask(tmp_path):
    """fake_ask's JSON review comes back unchanged through a cassette."""
    rec = cassettes.wrap(fake_ask, str(tmp_path), "record", model="fake", digest_fn=no_ollama)
    play = cassettes.wrap(must_not_call, str(tmp_path), "replay", model="fake", digest_fn=no_ollama)
    recorded = rec("review", schema={"a": 1})
    assert play("review", schema={"a": 1}) == recorded


def test_one_file_per_call_under_its_first_two_hex(tmp_path):
    """A call is stored at <folder>/<key[:2]>/<key>.json, with models.json naming the digest."""
    record_one(tmp_path)
    key = cassettes.cassette_key("stub", "sha256:abc", "sys", "p", 0.0, 100, False, {"type": "object"}, 7)
    assert os.path.exists(tmp_path / key[:2] / f"{key}.json")
    assert cassettes.read_json(str(tmp_path / "models.json")) == {"stub": "sha256:abc"}


@pytest.mark.parametrize("change", [{"prompt": "q"}, {"temperature": 0.7}, {"seed": 8}, {"system": "other"},
                                    {"max_tokens": 101}, {"schema": {"type": "array"}}])
def test_any_changed_input_is_a_miss(tmp_path, change):
    """Change the prompt, temperature, seed, system prompt, max_tokens or schema and replay has no answer."""
    record_one(tmp_path)
    args = {"prompt": "p", **CALL, **change}
    with pytest.raises(ProviderError, match="no recorded answer"):
        replayer(tmp_path)(**args)


def test_a_changed_model_digest_is_a_miss(tmp_path):
    """The same name with a new digest (model re-pulled) doesn't replay the old answers."""
    record_one(tmp_path)
    with pytest.raises(ProviderError, match="no recorded answer"):
        replayer(tmp_path, digest_fn=lambda m: "sha256:new")("p", **CALL)


def test_a_miss_says_what_to_do(tmp_path):
    """The miss message names the folder, the model and how to record again."""
    with pytest.raises(ProviderError) as e:
        replayer(tmp_path)("p", **CALL)
    msg = str(e.value)
    assert str(tmp_path) in msg and "stub" in msg and "--record" in msg and "HOTPATH_RECORD" in msg


def test_replay_offline_uses_the_recorded_digest(tmp_path):
    """Recorded with Ollama up, replayed with it off: the digest comes from models.json and the call hits."""
    recorded = record_one(tmp_path, digest_fn=fixed_digest)
    assert replayer(tmp_path, digest_fn=no_ollama)("p", **CALL) == recorded


def test_corrupt_cassette_is_a_clear_provider_error(tmp_path):
    """A cassette that isn't JSON gives a ProviderError naming the file, not a traceback."""
    record_one(tmp_path)
    key = cassettes.cassette_key("stub", "sha256:abc", "sys", "p", 0.0, 100, False, {"type": "object"}, 7)
    (tmp_path / key[:2] / f"{key}.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ProviderError, match="couldn't be read"):
        replayer(tmp_path)("p", **CALL)


def test_cassette_without_an_answer_is_a_clear_provider_error(tmp_path):
    """Valid JSON with no reply in it is also a ProviderError."""
    record_one(tmp_path)
    key = cassettes.cassette_key("stub", "sha256:abc", "sys", "p", 0.0, 100, False, {"type": "object"}, 7)
    (tmp_path / key[:2] / f"{key}.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ProviderError, match="no answer"):
        replayer(tmp_path)("p", **CALL)


def test_record_calls_through_once_per_call(tmp_path):
    """Record mode asks the inner ask_fn every time; it doesn't replay while recording."""
    ask, calls = counting_ask()
    rec = cassettes.wrap(ask, str(tmp_path), "record", model="stub", digest_fn=fixed_digest)
    rec("a", **CALL)
    rec("b", **CALL)
    assert calls == ["a", "b"]


def test_from_env_picks_replay_over_record(tmp_path):
    """HOTPATH_REPLAY wins if both are set (safer: never calls the model); neither leaves ask_fn as is."""
    _, mode, folder = cassettes.from_env(fake_ask, {"HOTPATH_REPLAY": str(tmp_path), "HOTPATH_RECORD": "other"})
    assert (mode, folder) == ("replay", str(tmp_path))
    assert cassettes.from_env(fake_ask, {"HOTPATH_RECORD": "r"})[1:] == ("record", os.path.join(cassettes.ROOT, "r"))
    assert cassettes.from_env(fake_ask, {}) == (fake_ask, "", "")


def test_model_digest_is_none_when_ollama_is_off(monkeypatch):
    """An unreachable Ollama gives None (cached), not an exception."""
    monkeypatch.setattr(cassettes.providers, "OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setattr(cassettes, "_digests", {})
    assert cassettes.model_digest("nothing") is None
    assert cassettes._digests == {}  # a failure isn't cached: Ollama may start later


def test_digest_is_looked_up_again_after_ollama_was_off(monkeypatch):
    """Ollama down on the first lookup, up on the second: the second gets the real digest, not a cached None."""
    import requests

    class Tags:
        """A /api/tags reply listing one model."""
        def raise_for_status(self):
            """Succeed like a 200 reply."""
        def json(self):
            """Return the model list."""
            return {"models": [{"name": "m", "digest": "sha256:real"}]}

    replies = [requests.exceptions.ConnectionError(), Tags()]

    def get(*args, **kwargs):
        """Fail the first time, answer the second."""
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    monkeypatch.setattr(cassettes, "_digests", {})
    monkeypatch.setattr(cassettes.requests, "get", get)
    assert cassettes.model_digest("m") is None
    assert cassettes.model_digest("m") == "sha256:real"


def test_optimize_replayed_twice_gives_the_same_findings_and_decision(tmp_path):
    """A whole Optimize run (review, samples, fix) recorded once replays twice to the same result, model untouched."""
    import agent

    code = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "examples", "map_orderbook.cpp"),
                encoding="utf-8").read()

    def stub_check(original, rewrite):
        """A deterministic FAIL, so the loop also samples and asks for a fix."""
        return {"verdict": "FAIL", "speedup": None, "message": f"FAIL: differs ({len(rewrite)})", "within_noise": False}

    def summary(r):
        """The parts of a run that come from the model's answers."""
        return (r["review"]["review"]["findings"], [(x["rewrite"], x["note"]) for x in r["rounds"]], r["decision"],
                r["reason"], r["tokens_in"], r["tokens_out"])

    rec = cassettes.wrap(fake_ask, str(tmp_path), "record", model="fake", digest_fn=no_ollama)
    first = summary(agent.optimize(code, ask_fn=rec, check_fn=stub_check))
    play = cassettes.wrap(must_not_call, str(tmp_path), "replay", model="fake", digest_fn=no_ollama)
    assert summary(agent.optimize(code, ask_fn=play, check_fn=stub_check)) == first
    assert summary(agent.optimize(code, ask_fn=play, check_fn=stub_check)) == first


def test_concurrent_recordings_never_fail_or_lose_a_model(tmp_path):
    """Review and Optimize can record at the same time: no save fails, and models.json keeps every model."""
    import json
    import threading

    errors = []

    def record_many(model):
        """Record 40 calls for one model name."""
        ask, _ = counting_ask()
        rec = cassettes.wrap(ask, str(tmp_path), "record", model=model, digest_fn=lambda m: f"sha256:{m}")
        try:
            for n in range(40):
                rec(f"{model}-{n}", **CALL)
        except Exception as e:  # any save error is the bug
            errors.append(e)
    threads = [threading.Thread(target=record_many, args=(f"m{i}",)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    models = json.loads((tmp_path / cassettes.MODELS_FILE).read_text(encoding="utf-8"))
    assert models == {f"m{i}": f"sha256:m{i}" for i in range(6)}


def test_a_changed_context_window_is_a_miss(tmp_path, monkeypatch):
    """ollama_ask sends NUM_CTX; a tape recorded with another window would replay answers the model wouldn't give now."""
    record_one(tmp_path)
    monkeypatch.setattr(cassettes.providers, "NUM_CTX", 4096)
    with pytest.raises(ProviderError, match="no recorded answer"):
        replayer(tmp_path)("p", **CALL)


def test_relative_cassette_folder_is_under_the_repo_wherever_the_app_starts(tmp_path, monkeypatch):
    """HOTPATH_REPLAY=cassettes/demo means the repo's folder even when started from another folder."""
    monkeypatch.chdir(tmp_path)
    _, _, folder = cassettes.from_env(fake_ask, {"HOTPATH_REPLAY": os.path.join("cassettes", "demo")})
    assert folder == os.path.join(cassettes.ROOT, "cassettes", "demo")
