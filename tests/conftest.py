"""Shared test setup: traces go to a temporary folder, never into the repo's runs/; the sanitizer stage is off
unless a test asks for it (it adds 5-10 s per check(); tests/test_sanitize.py turns it on)."""

import pytest

import runlog
import verify
import versions


@pytest.fixture(autouse=True)
def traces_in_tmp(tmp_path, monkeypatch):
    """Point runlog.RUNS_DIR at this test's temporary folder."""
    monkeypatch.setattr(runlog, "RUNS_DIR", str(tmp_path / "runs"))


@pytest.fixture(autouse=True)
def sanitizers_off_by_default(monkeypatch):
    """Skip the WSL sanitizer stage in check(); a test that needs it sets verify.SANITIZE back to True."""
    monkeypatch.setattr(verify, "SANITIZE", False)


@pytest.fixture(autouse=True)
def no_digest_lookup(monkeypatch):
    """Pin the model digest in traces so tests never ask Ollama's /api/tags."""
    monkeypatch.setattr(versions, "digest_of", lambda model, replay_dir: "test-digest")
