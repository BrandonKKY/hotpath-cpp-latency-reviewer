"""ollama_ask turns every requests failure and bad reply into a ProviderError the user can act on (no real model)."""

import pytest
import requests

import providers
from providers import ProviderError, ollama_ask


class FakeResponse:
    """A stand-in for requests.Response with a status, a body and a JSON payload."""

    def __init__(self, status=200, payload=None, text=""):
        """Store what the fake server sends back."""
        self.status_code = status
        self._payload = payload
        self.text = text

    def raise_for_status(self):
        """Raise HTTPError for 4xx/5xx like requests does."""
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(response=self)

    def json(self):
        """Return the payload, or raise ValueError like requests does for a body that isn't JSON."""
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def post_raising(exc):
    """Return a requests.post replacement that raises exc."""
    def post(*args, **kwargs):
        """Raise the given exception instead of sending a request."""
        raise exc
    return post


def post_returning(response):
    """Return a requests.post replacement that returns response."""
    return lambda *args, **kwargs: response


@pytest.mark.parametrize("exc, expected", [
    (requests.exceptions.ConnectionError(), "isn't running"),
    (requests.exceptions.Timeout(), "took too long"),
    (requests.exceptions.MissingSchema(), "isn't a valid URL"),
    (requests.exceptions.InvalidURL(), "isn't a valid URL"),
    (requests.exceptions.ChunkedEncodingError(), "Couldn't talk to Ollama"),
])
def test_network_errors_become_actionable_messages(monkeypatch, exc, expected):
    """Each network failure gives its own message, never a raw requests exception."""
    monkeypatch.setattr(providers.requests, "post", post_raising(exc))
    with pytest.raises(ProviderError, match=expected):
        ollama_ask("hi")


def test_missing_model_says_how_to_pull_it(monkeypatch):
    """A 404 'model not found' names the ollama pull command for the configured model."""
    body = '{"error":"model \\"x\\" not found, try pulling it first"}'
    monkeypatch.setattr(providers.requests, "post", post_returning(FakeResponse(404, text=body)))
    with pytest.raises(ProviderError, match=f"ollama pull {providers.OLLAMA_MODEL}"):
        ollama_ask("hi")


def test_other_http_error_shows_status_and_start_of_body(monkeypatch):
    """A 500 shows the status code and the first part of the server's message."""
    monkeypatch.setattr(providers.requests, "post", post_returning(FakeResponse(500, text="out of memory")))
    with pytest.raises(ProviderError, match="error 500: out of memory"):
        ollama_ask("hi")


@pytest.mark.parametrize("payload", [ValueError("not json"), {"message": {"content": "  "}}, {"message": None}, []])
def test_unreadable_or_empty_replies_are_errors(monkeypatch, payload):
    """A body that isn't JSON, an empty answer or a wrong shape is a ProviderError, not a crash."""
    monkeypatch.setattr(providers.requests, "post", post_returning(FakeResponse(200, payload)))
    with pytest.raises(ProviderError):
        ollama_ask("hi")


def test_good_reply_returns_the_common_dict(monkeypatch):
    """A normal reply gives answer, finish, model and token counts, the shape every provider returns."""
    payload = {"message": {"content": "{}"}, "done_reason": "stop", "model": "m", "prompt_eval_count": 7,
               "eval_count": 3}
    monkeypatch.setattr(providers.requests, "post", post_returning(FakeResponse(200, payload)))
    assert ollama_ask("hi") == {"answer": "{}", "finish": "stop", "model": "m", "tokens_in": 7, "tokens_out": 3}
