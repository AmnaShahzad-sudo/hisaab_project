"""OpenRouter client for Hisaab's language-model requests."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

load_dotenv()

LLM_MODEL = os.getenv("HISAAB_LLM_MODEL", "openai/gpt-4o-mini")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


class ModelUnavailable(RuntimeError):
    """OpenRouter is unreachable, misconfigured, or cannot serve the model."""


def _chat(messages, json_mode):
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
        with urlopen(request, timeout=60) as response:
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
