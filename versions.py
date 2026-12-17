"""Version pins for traces and eval rows: which model, prompts, catalog, compiler and commit produced a result."""

import functools
import hashlib
import json
import os
import subprocess

import cassettes
import verify
from prompts import FIX_SYSTEM_PROMPT, SYSTEM_PROMPT
from schema import CATALOG

ROOT = os.path.dirname(os.path.abspath(__file__))


def sha12(text):
    """Return the first 12 hex of the sha256 of a string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def first_line(cmd):
    """Run a short command in the repo and return its first output line, or "unknown" if it fails."""
    try:
        out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=10, errors="replace")  # odd bytes: no crash
        lines = out.stdout.strip().splitlines()
        return lines[0].strip() if out.returncode == 0 and lines else "unknown"
    except (OSError, subprocess.SubprocessError, ValueError):
        return "unknown"


@functools.lru_cache(maxsize=1)
def gxx_version():
    """Return the first line of `g++ --version` (cached), or "unknown"."""
    return first_line([verify.GXX, "--version"])


@functools.lru_cache(maxsize=1)
def git_commit():
    """Return the short hash of HEAD (cached), or "unknown" if git can't say."""
    return first_line(["git", "rev-parse", "--short", "HEAD"])


def digest_of(model, replay_dir):
    """Return the model's digest from Ollama, else (replaying) from the cassette folder, else "unknown"."""
    digest = cassettes.model_digest(model)
    if digest is None and replay_dir:
        try:
            digest = cassettes.recorded_digest(replay_dir, model)
        except cassettes.ProviderError:
            digest = None  # a broken models.json already fails the replayed calls; the pin just says unknown
    return digest or "unknown"


def collect(model, replay_dir=""):
    """Return the versions dict: model and digest, prompt and catalog hashes, g++ version, git commit, replay on/off."""
    return {"model": model, "model_digest": digest_of(model, replay_dir),
            "system_prompt_sha": sha12(SYSTEM_PROMPT), "fix_system_prompt_sha": sha12(FIX_SYSTEM_PROMPT),
            "catalog_sha": sha12(json.dumps(CATALOG, sort_keys=True)),  # parsed, so CRLF/LF checkouts agree
            "gxx": gxx_version(), "git_commit": git_commit(), "replay": bool(replay_dir)}
