"""
The one place Hisaab talks to a language model.

Three providers, tried in this order:
- groq: hosted, very fast, needs GROQ_API_KEY.
- openrouter: hosted, needs OPENROUTER_API_KEY.
- ollama: a model on this computer, slower, nothing leaves it.

A hosted provider without a key is skipped. If a call fails (no internet, rate
limit, no credit) the next provider is tried. Hosted providers receive the
question and a description of the data: column names, product and customer
names, and three example rows.

HISAAB_LLM_PROVIDER picks exactly one provider and turns the backups off, so
"ollama" guarantees that nothing leaves the computer.
"""

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("uvicorn.error")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/api/chat"
# keep the local model in memory: loading it takes 1-2 minutes without a GPU
OLLAMA_KEEP_ALIVE = "30m"

NAMES = {"groq": "Groq", "openrouter": "OpenRouter", "ollama": "Ollama"}
MODELS = {
    "groq": os.getenv("HISAAB_GROQ_MODEL", "").strip() or "openai/gpt-oss-120b",
    "openrouter": os.getenv("HISAAB_LLM_MODEL", "").strip() or "openai/gpt-4o-mini",
    "ollama": os.getenv("HISAAB_OLLAMA_MODEL", "").strip() or "llama3.1",
}


def provider_chain(chosen, groq_key, openrouter_key):
    """The providers to try, in order."""
    if chosen:
        if chosen not in NAMES:
            raise RuntimeError(
                "HISAAB_LLM_PROVIDER must be 'groq', 'openrouter' or 'ollama'."
            )
        return [chosen]
    chain = ["groq"] if groq_key else []
    if openrouter_key:
        chain.append("openrouter")
    return chain + ["ollama"]


CHAIN = provider_chain(
    os.getenv("HISAAB_LLM_PROVIDER", "").strip().lower(), GROQ_API_KEY, OPENROUTER_API_KEY
)
LLM_MODEL = MODELS[CHAIN[0]]


class ModelUnavailable(RuntimeError):
    """The provider is unreachable, misconfigured, or cannot serve the model."""


def warm_up():
    """Load the local model in the background so the first question is faster."""
    if "ollama" in CHAIN:
        try:
            _chat_ollama([{"role": "user", "content": "ok"}], json_mode=False)
        except ModelUnavailable:
            pass  # Ollama is not running: rules and forecasts still work


def _chat(messages, json_mode):
    for position, provider in enumerate(CHAIN):
        try:
            if provider == "ollama":
                return _chat_ollama(messages, json_mode)
            return _chat_hosted(provider, messages, json_mode)
        except ModelUnavailable as error:
            if position == len(CHAIN) - 1:
                raise
            log.warning("%s. Trying %s instead.", error, NAMES[CHAIN[position + 1]])


def _chat_ollama(messages, json_mode):
    payload = {
        "model": MODELS["ollama"],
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


def _chat_hosted(provider, messages, json_mode):
    """Groq and OpenRouter share the same request and response format."""
    name, model = NAMES[provider], MODELS[provider]
    if provider == "groq":
        url, key, timeout = GROQ_URL, GROQ_API_KEY, 15
    else:
        url, key, timeout = OPENROUTER_URL, OPENROUTER_API_KEY, 30
    if not key:
        raise ModelUnavailable(f"{provider.upper()}_API_KEY is not configured.")

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 1200,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if provider == "groq" and model.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "low"  # these models think first; keep it short

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "User-Agent": "python-client/1.0",  # Groq may block urllib's default one
    }
    if provider == "openrouter":
        headers["X-Title"] = "Hisaab"
    request = Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read()
    except HTTPError as error:
        try:
            detail = json.loads(error.read()).get("error", {}).get("message", "")
        except (json.JSONDecodeError, AttributeError, UnicodeDecodeError):
            detail = ""
        suffix = f": {detail[:240]}" if detail else ""
        raise ModelUnavailable(f"{name} returned HTTP {error.code}{suffix}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise ModelUnavailable(f"Could not reach {name}: {error}") from error

    try:
        data = json.loads(body)
        content = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError, UnicodeDecodeError) as error:
        raise ModelUnavailable(f"{name} returned an unexpected response.") from error
    if not isinstance(content, str) or not content.strip():
        raise ModelUnavailable(f"{name} returned an empty response.")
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
    if CHAIN == ["ollama"]:
        return (
            "The AI assistant is not available. Start Ollama and make sure the "
            f"model is installed (ollama pull {MODELS['ollama']}), or add a "
            "GROQ_API_KEY or OPENROUTER_API_KEY to the .env file and restart the "
            "backend."
        )
    if "ollama" in CHAIN:
        hosted = " and ".join(NAMES[p] for p in CHAIN if p != "ollama")
        return (
            f"The AI assistant is not available: {hosted} failed and the Ollama "
            "backup is not running. Check the internet connection and the API "
            "keys, or start Ollama."
        )
    name = NAMES[CHAIN[0]]
    return (
        f"The AI assistant is not available: {name} could not answer. Check that "
        f"{CHAIN[0].upper()}_API_KEY is set in the .env file, the account's limits "
        "or credit, and the configured model."
    )
