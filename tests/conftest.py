"""Shared test setup: traces go to a temporary folder, never into the repo's runs/."""

import pytest

import runlog


@pytest.fixture(autouse=True)
def traces_in_tmp(tmp_path, monkeypatch):
    """Point runlog.RUNS_DIR at this test's temporary folder."""
    monkeypatch.setattr(runlog, "RUNS_DIR", str(tmp_path / "runs"))
