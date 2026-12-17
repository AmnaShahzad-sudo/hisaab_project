"""
The one place Hisaab talks to a language model.

Two providers:
- openrouter: hosted models, fast, needs OPENROUTER_API_KEY. The question and
  a description of the data (column names, product and customer names, three
  example rows) leave the computer.
- ollama: a model on this computer, slower, nothing leaves it.

HISAAB_LLM_PROVIDER picks exactly one. Left empty, Hisaab uses OpenRouter when
a key is set and falls back to Ollama if a call fails; without a key it uses
Ollama. It never falls back the other way, so local data stays local.
"""

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("uvicorn.error")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/api/chat"
# keep the local model in memory: loading it takes 1-2 minutes without a GPU
OLLAMA_KEEP_ALIVE = "30m"

_CHOSEN = os.getenv("HISAAB_LLM_PROVIDER", "").strip().lower()
PROVIDER = _CHOSEN or ("openrouter" if OPENROUTER_API_KEY else "ollama")
# use Ollama when an OpenRouter call fails; off when a provider is chosen
FALLBACK = not _CHOSEN and PROVIDER == "openrouter"
if PROVIDER not in ("openrouter", "ollama"):
    raise RuntimeError("HISAAB_LLM_PROVIDER must be 'openrouter' or 'ollama'.")

OLLAMA_MODEL = os.getenv("HISAAB_OLLAMA_MODEL", "llama3.1")
LLM_MODEL = (
    os.getenv("HISAAB_LLM_MODEL", "openai/gpt-4o-mini")
    if PROVIDER == "openrouter" else OLLAMA_MODEL
)


class ModelUnavailable(RuntimeError):
    """The provider is unreachable, misconfigured, or cannot serve the model."""


def warm_up():
    """Load the local model in the background so the first question is faster."""
    if PROVIDER == "ollama" or FALLBACK:
        try:
            _chat_ollama([{"role": "user", "content": "ok"}], json_mode=False)
        except ModelUnavailable:
            pass  # Ollama is not running: rules and forecasts still work


def _chat(messages, json_mode):
    if PROVIDER == "ollama":
        return _chat_ollama(messages, json_mode)
    try:
        return _chat_openrouter(messages, json_mode)
    except ModelUnavailable as error:
        if not FALLBACK:
            raise
        log.warning("%s. Using Ollama (%s) instead.", error, OLLAMA_MODEL)
        return _chat_ollama(messages, json_mode)


def _chat_ollama(messages, json_mode):
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0},
        "keep_alive": OLLAMA_KEEP_ALIVE,
    }
    if json_mode:
        payload["format"] = "json"
    request = Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=300) as response:
            return json.loads(response.read())["message"]["content"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ModelUnavailable(f"Ollama could not answer: {error}") from error


def _chat_openrouter(messages, json_mode):
    if not OPENROUTER_API_KEY:
        raise ModelUnavailable("OPENROUTER_API_KEY is not configured.")

    payload = {
        "model": LLM_MODEL,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 1200,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    request = Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
            "X-Title": "Hisaab",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=30) as response:
            body = response.read()
    except HTTPError as error:
        try:
            detail = json.loads(error.read()).get("error", {}).get("message", "")
        except (json.JSONDecodeError, AttributeError, UnicodeDecodeError):
            detail = ""
        suffix = f": {detail[:240]}" if detail else ""
        raise ModelUnavailable(f"OpenRouter returned HTTP {error.code}{suffix}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ModelUnavailable(f"Could not reach OpenRouter: {error}") from error

    try:
        data = json.loads(body)
        content = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError, UnicodeDecodeError) as error:
        raise ModelUnavailable("OpenRouter returned an unexpected response.") from error
    if not isinstance(content, str) or not content.strip():
        raise ModelUnavailable("OpenRouter returned an empty response.")
    return content


def chat_json(system, user):
    """Ask for a JSON object. Raises ValueError if the response is not JSON."""
    text = _chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        json_mode=True,
    )
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("model did not return a JSON object")
    return data


def chat_text(prompt):
    return _chat([{"role": "user", "content": prompt}], json_mode=False)


def unavailable_message():
    if PROVIDER == "ollama":
        return (
            "The AI assistant is not available. Start Ollama and make sure the "
            f"model is installed (ollama pull {LLM_MODEL}), or add "
            "OPENROUTER_API_KEY to the .env file and restart the backend."
        )
    if FALLBACK:
        return (
            "The AI assistant is not available: OpenRouter failed and the Ollama "
            "backup is not running. Check the internet connection and the "
            "OpenRouter key and credit, or start Ollama."
        )
    if not OPENROUTER_API_KEY:
        return (
            "The AI assistant is not available because an OpenRouter API key is "
            "not configured. Add "
            "OPENROUTER_API_KEY to the backend .env file, then restart the backend."
        )
    return (
        "OpenRouter could not complete this request. Check the API key, account "
        "credits or spend limit, and the configured model."
    )
