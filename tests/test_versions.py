"""Version pins: the digest falls back to the cassette folder offline, and a failing command reads "unknown"."""

import json

import cassettes
import versions
from versions import digest_of as real_digest_of  # taken before conftest stubs versions.digest_of


def test_digest_comes_from_the_cassette_folder_when_ollama_is_off(tmp_path, monkeypatch):
    """Replaying offline, the trace's digest is the one recorded in models.json."""
    monkeypatch.setattr(cassettes, "model_digest", lambda model: None)
    (tmp_path / "models.json").write_text(json.dumps({"m": "sha256:rec"}), encoding="utf-8")
    assert real_digest_of("m", str(tmp_path)) == "sha256:rec"
    assert real_digest_of("m", "") == "unknown"


def test_broken_models_json_pins_unknown(tmp_path, monkeypatch):
    """A corrupt models.json doesn't break the trace; the digest just reads unknown."""
    monkeypatch.setattr(cassettes, "model_digest", lambda model: None)
    (tmp_path / "models.json").write_text("{nope", encoding="utf-8")
    assert real_digest_of("m", str(tmp_path)) == "unknown"


def test_a_command_that_fails_reads_unknown():
    """A missing program gives "unknown" instead of raising."""
    assert versions.first_line(["no-such-program-hotpath"]) == "unknown"


def test_prompt_hashes_change_with_the_prompt():
    """sha12 is 12 hex and differs for different text."""
    assert len(versions.sha12("a")) == 12 and versions.sha12("a") != versions.sha12("b")


def test_output_that_isnt_valid_text_reads_as_text_not_a_crash():
    """A g++ that prints bytes the code page can't decode (0x81 in cp1252) still gives a line, not UnicodeDecodeError."""
    import sys
    line = versions.first_line([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'g++ \\x81 16.2\\n')"])
    assert line.startswith("g++") and "16.2" in line
