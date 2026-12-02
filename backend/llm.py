"""
The one place Hisaab talks to a language model (local Ollama for now).

Change the model with the HISAAB_LLM_MODEL environment variable, e.g.
"qwen2.5:7b", "qwen2.5-coder:7b" or "llama3.1" (default). Swapping in a
cloud API later only means changing the two functions below.
"""

import json
import os

LLM_MODEL = os.getenv("HISAAB_LLM_MODEL", "llama3.1")

# keep the model in memory between questions (loading it takes ~1-2 min on
# a laptop without a GPU)
KEEP_ALIVE = os.getenv("HISAAB_LLM_KEEP_ALIVE", "30m")


class ModelUnavailable(RuntimeError):
    """Ollama is not running, or the model is not installed."""


def warm_up():
    """Load the model in the background so the first question is not slow."""
    try:
        _chat([{"role": "user", "content": "ok"}], json_mode=False)
    except Exception:
        pass  # Ollama not running: rule answers still work


def _chat(messages, json_mode):
    try:
        from ollama import chat

        response = chat(
            model=LLM_MODEL,
            messages=messages,
            format="json" if json_mode else "",
            options={"temperature": 0},  # same question -> same query
            keep_alive=KEEP_ALIVE,
        )
    except Exception as error:  # connection refused, model not found, ...
        raise ModelUnavailable(str(error)) from error
    return response["message"]["content"]


def chat_json(system, user):
    """Ask for a JSON object. Returns a dict (raises ValueError if not JSON)."""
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
    return (
        "The AI assistant is not available right now. Make sure Ollama is "
        f"running and the model '{LLM_MODEL}' is installed "
        f"(ollama pull {LLM_MODEL})."
    )
