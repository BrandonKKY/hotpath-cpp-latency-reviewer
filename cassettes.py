"""Record/replay of model calls ("cassettes"): one JSON file per call, so demos and evals repeat without the model."""

import hashlib
import json
import os
import tempfile
import threading

import requests

import providers
from providers import ProviderError

ROOT = os.path.dirname(os.path.abspath(__file__))  # relative cassette folders are under the repo, like runs/
MODELS_FILE = "models.json"  # <folder>/models.json maps model name -> digest, so replay works with Ollama off
_models_lock = threading.Lock()  # Review and Optimize run on separate Gradio threads; models.json is shared
_digests = {}  # model name -> digest, cached once found; a failed lookup is retried on the next call


def model_digest(model):
    """Return the model's digest from Ollama's /api/tags (cached once found), or None if Ollama can't say."""
    if model in _digests:
        return _digests[model]
    digest = None
    try:
        r = requests.get(f"{providers.OLLAMA_HOST}/api/tags", timeout=3)  # lists installed models; runs no inference
        r.raise_for_status()
        for m in r.json().get("models", []):
            if model in (m.get("name"), m.get("model")) or m.get("name") == f"{model}:latest":
                digest = m.get("digest")
                break
    except (requests.exceptions.RequestException, ValueError, AttributeError, TypeError):
        digest = None  # Ollama off or an odd reply: the caller falls back to the cassette folder's models.json
    if digest is not None:  # caching None would key every later call on "unknown", even once Ollama is up
        _digests[model] = digest
    return digest


def cassette_key(model, digest, system, prompt, temperature, max_tokens, json_mode, schema, seed, num_ctx=None):
    """Return the sha256 hex of everything that decides the model's answer (num_ctx None = providers.NUM_CTX now)."""
    fields = {"model": model, "digest": digest, "system": system, "prompt": prompt, "temperature": temperature,
              "max_tokens": max_tokens, "json_mode": json_mode, "seed": seed,
              "schema": json.dumps(schema, sort_keys=True),
              "num_ctx": providers.NUM_CTX if num_ctx is None else num_ctx}  # ollama_ask sends it; a smaller window cuts prompts
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode("utf-8")).hexdigest()


def cassette_path(folder, key):
    """Return <folder>/<first 2 hex>/<key>.json, the file one call is stored in."""
    return os.path.join(folder, key[:2], key + ".json")


def read_json(path):
    """Read a JSON file; raise ProviderError with the path if it is unreadable or not JSON."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:  # ValueError covers JSONDecodeError and bad UTF-8
        raise ProviderError(f"The cassette file {path} couldn't be read ({type(e).__name__}). "
                            "Delete it and record again.") from e


def write_json(path, data):
    """Write data as JSON via a temp file and a rename, so a crash never leaves half a cassette; raise ProviderError if it can't."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")  # unique, so two writers never share it
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, sort_keys=True)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)  # only left behind if the dump or the rename failed
    except (OSError, TypeError) as e:
        raise ProviderError(f"Couldn't save the cassette {path} ({e}).") from e


def recorded_digest(folder, model):
    """Return the digest recorded for model in <folder>/models.json, or None if there is none."""
    path = os.path.join(folder, MODELS_FILE)
    if not os.path.exists(path):
        return None
    data = read_json(path)
    return data.get(model) if isinstance(data, dict) else None


def wrap(ask_fn, folder, mode, model=None, digest_fn=model_digest):
    """Return an ask function like ollama_ask that records (mode "record") or replays (mode "replay") through folder.

    model is the name put in the key; None means providers.OLLAMA_MODEL at call time (evals --model sets it).
    Replay never calls ask_fn: a call that wasn't recorded raises ProviderError.
    """
    if mode not in ("record", "replay"):
        raise ValueError(f"mode must be 'record' or 'replay', not {mode!r}")

    def digest_for(name):
        """Return the digest to key on: Ollama's, else (replay) the recorded one, else "unknown"."""
        digest = digest_fn(name)
        if digest is None and mode == "replay":
            digest = recorded_digest(folder, name)
        return digest or "unknown"

    def ask(prompt, system="", temperature=0.2, max_tokens=1500, json_mode=False, schema=None, seed=42):
        """Answer from the cassette (replay) or ask the model and save its answer (record)."""
        name = model or providers.OLLAMA_MODEL
        digest = digest_for(name)
        key = cassette_key(name, digest, system, prompt, temperature, max_tokens, json_mode, schema, seed)
        path = cassette_path(folder, key)
        if mode == "replay":
            if not os.path.exists(path):
                raise ProviderError(f"Replay: no recorded answer for this call in {folder} (key {key[:12]}, model "
                                    f"{name}). The prompt, settings or model changed since it was recorded; "
                                    "record again with --record or HOTPATH_RECORD.")
            data = read_json(path)
            reply = data.get("reply") if isinstance(data, dict) else None
            if not isinstance(reply, dict) or not isinstance(reply.get("answer"), str):
                raise ProviderError(f"The cassette file {path} has no answer in it. Delete it and record again.")
            return reply
        reply = ask_fn(prompt, system=system, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
                       schema=schema, seed=seed)
        write_json(path, {"request": {"model": name, "digest": digest, "temperature": temperature,
                                      "max_tokens": max_tokens, "json_mode": json_mode, "seed": seed,
                                      "system_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest(),
                                      "prompt_head": prompt[:200]},
                          "reply": reply})
        models_path = os.path.join(folder, MODELS_FILE)
        with _models_lock:  # read-change-write; without the lock two threads drop each other's entry or clash on Windows
            models = read_json(models_path) if os.path.exists(models_path) else {}
            if not isinstance(models, dict):
                models = {}
            if models.get(name) != digest:
                write_json(models_path, {**models, name: digest})
        return reply

    return ask


def from_env(ask_fn, environ=None):
    """Return (ask function, mode, folder) from HOTPATH_REPLAY / HOTPATH_RECORD; replay wins if both are set.

    With neither set it is (ask_fn, "", "") and nothing changes.
    """
    env = os.environ if environ is None else environ
    replay, record = env.get("HOTPATH_REPLAY", "").strip(), env.get("HOTPATH_RECORD", "").strip()
    # .env is found from any folder, so anchor a relative path on the repo, not on wherever the app was started
    replay, record = [os.path.join(ROOT, p) if p and not os.path.isabs(p) else p for p in (replay, record)]
    if replay:
        return wrap(ask_fn, replay, "replay"), "replay", replay
    if record:
        return wrap(ask_fn, record, "record"), "record", record
    return ask_fn, "", ""
