"""LLM providers for HotPath: every provider takes the same arguments and returns the same dict."""

import json
import os

import requests
from dotenv import load_dotenv

load_dotenv()  # read .env; variables already set in the shell win
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")  # no trailing / so URLs aren't //api/chat
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
NUM_CTX = 16384  # context window in tokens (prompt + answer); 7B model + 16k fits in 8 GB VRAM


class ProviderError(Exception):
    """Raised for any provider failure; the message is a sentence the user can act on."""


def ollama_ask(prompt, system="", temperature=0.2, max_tokens=1500, json_mode=False, schema=None, seed=42):
    """Send one prompt to the local Ollama model and return answer, finish reason, model and token counts."""
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "stream": False,  # one complete reply, not a token stream
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,  # cap on output tokens
            "num_ctx": NUM_CTX,  # Ollama's default window is small and silently cuts long prompts
            "seed": seed,  # same prompt + seed -> same answer, so demos and evals are repeatable
        },
    }
    if schema is not None:
        payload["format"] = schema  # structured output: Ollama can only produce JSON matching this schema
    elif json_mode:
        payload["format"] = "json"  # any valid JSON

    try:
        r = requests.post(f"{OLLAMA_HOST}/api/chat", json=payload, timeout=300)
        r.raise_for_status()
    except (requests.exceptions.MissingSchema, requests.exceptions.InvalidSchema,
            requests.exceptions.InvalidURL) as e:
        raise ProviderError(f"OLLAMA_HOST '{OLLAMA_HOST}' isn't a valid URL. Use e.g. http://localhost:11434 in .env.") from e
    except requests.exceptions.ConnectionError as e:
        raise ProviderError(f"Ollama isn't running at {OLLAMA_HOST}. Start it with `ollama serve`.") from e
    except requests.exceptions.Timeout as e:
        raise ProviderError("Ollama took too long. Try a smaller model in OLLAMA_MODEL.") from e
    except requests.exceptions.HTTPError as e:
        body = e.response.text
        if e.response.status_code == 404 and "model" in body and "not found" in body:
            raise ProviderError(f"Model '{OLLAMA_MODEL}' isn't installed. Run `ollama pull {OLLAMA_MODEL}`.") from e
        raise ProviderError(f"Ollama returned error {e.response.status_code}: {body[:200]}") from e
    except requests.exceptions.RequestException as e:  # any other network problem, e.g. cut off mid-reply
        raise ProviderError(f"Couldn't talk to Ollama ({type(e).__name__}). Try again.") from e

    try:
        data = r.json()
    except ValueError as e:  # the reply body wasn't JSON
        raise ProviderError("Ollama sent a reply that couldn't be read.") from e

    message = data.get("message") if isinstance(data, dict) else None
    content = (message.get("content") if isinstance(message, dict) else None) or ""
    if not isinstance(content, str) or not content.strip():
        raise ProviderError("The model returned an empty answer. Try again.")

    return {
        "answer": content,
        "finish": data.get("done_reason", "unknown"),
        "model": data.get("model", OLLAMA_MODEL),
        "tokens_in": data.get("prompt_eval_count", 0),
        "tokens_out": data.get("eval_count", 0),
    }


def fake_ask(prompt, system="", temperature=0.2, max_tokens=1500, json_mode=False, schema=None, seed=42):
    """Pretend provider for tests: same inputs and output dict as ollama_ask, but no network call."""
    if json_mode or schema is not None:
        answer = json.dumps({
            "status": "ok",
            "message": "",
            "findings": [{
                "line": 2,
                "evidence": "return input.size();",
                "pattern_id": "short_circuit",  # must match an id in catalog.json
                "problem": "The expensive check runs before the cheap one.",
                "fix": "Put the cheap, usually-false condition first in the &&.",
                "expected_impact": "medium",
            }],
            "rewritten_code": "uint64_t run(const std::vector<uint64_t>& input) { return 0; }",
        })
    else:
        answer = "This is a fake answer from fake_ask."
    return {"answer": answer, "finish": "stop", "model": "fake", "tokens_in": 0, "tokens_out": 0}


if __name__ == "__main__":
    try:
        result = ollama_ask("Reply with OK")
        print(f"{result['model']}: {result['answer']!r} ({result['tokens_in']} in, {result['tokens_out']} out)")
    except ProviderError as e:
        print("Error:", e)
