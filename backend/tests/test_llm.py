import io
import json
from urllib.error import HTTPError

import pytest

import llm


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


def test_chat_sends_json_mode_request_to_openrouter(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return FakeResponse(
            b'{"choices":[{"message":{"content":"{\\"sql\\":\\"SELECT 1\\"}"}}]}'
        )

    monkeypatch.setattr(llm, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(llm, "urlopen", fake_urlopen)

    result = llm._chat(
        [{"role": "user", "content": "query"}],
        json_mode=True,
    )

    request, timeout = calls[0]
    payload = json.loads(request.data)
    assert result == '{"sql":"SELECT 1"}'
    assert request.full_url == llm.OPENROUTER_URL
    assert request.get_header("Authorization") == "Bearer test-key"
    assert request.get_header("Content-type") == "application/json"
    assert payload["model"] == llm.LLM_MODEL
    assert payload["response_format"] == {"type": "json_object"}
    assert timeout == 30


def test_missing_openrouter_key_fails_before_network_request(monkeypatch):
    monkeypatch.setattr(llm, "OPENROUTER_API_KEY", "")
    monkeypatch.setattr(
        llm, "urlopen", lambda *_args, **_kwargs: pytest.fail("unexpected request")
    )

    with pytest.raises(llm.ModelUnavailable, match="OPENROUTER_API_KEY"):
        llm.chat_text("hello")


def test_openrouter_http_error_does_not_expose_api_key(monkeypatch):
    def fail_request(request, timeout):
        raise HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error":{"message":"Invalid API key"}}'),
        )

    monkeypatch.setattr(llm, "OPENROUTER_API_KEY", "private-test-key")
    monkeypatch.setattr(llm, "urlopen", fail_request)

    with pytest.raises(llm.ModelUnavailable) as error:
        llm.chat_text("hello")

    assert "HTTP 401" in str(error.value)
    assert "Invalid API key" in str(error.value)
    assert "private-test-key" not in str(error.value)


def test_ollama_provider_stays_on_this_computer(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        return FakeResponse(b'{"message":{"content":"{\\"sql\\":null}"}}')

    monkeypatch.setattr(llm, "PROVIDER", "ollama")
    monkeypatch.setattr(llm, "urlopen", fake_urlopen)

    assert llm.chat_json("system", "question") == {"sql": None}
    assert [c.full_url for c in calls] == [llm.OLLAMA_URL]
    assert json.loads(calls[0].data)["format"] == "json"


def test_ollama_not_running_gives_a_helpful_message(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(llm, "PROVIDER", "ollama")
    monkeypatch.setattr(llm, "urlopen", refuse)

    with pytest.raises(llm.ModelUnavailable):
        llm.chat_text("hello")
    assert "Ollama" in llm.unavailable_message()


def _openrouter_down(request, timeout):
    if request.full_url == llm.OPENROUTER_URL:
        raise HTTPError(request.full_url, 402, "No credit", {}, io.BytesIO(b"{}"))
    assert json.loads(request.data)["model"] == llm.OLLAMA_MODEL
    return FakeResponse(b'{"message":{"content":"from ollama"}}')


def test_failed_openrouter_call_falls_back_to_ollama(monkeypatch):
    monkeypatch.setattr(llm, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(llm, "FALLBACK", True)
    monkeypatch.setattr(llm, "urlopen", _openrouter_down)
    assert llm.chat_text("hello") == "from ollama"


def test_no_fallback_when_openrouter_is_chosen_explicitly(monkeypatch):
    monkeypatch.setattr(llm, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(llm, "FALLBACK", False)
    monkeypatch.setattr(llm, "urlopen", _openrouter_down)
    with pytest.raises(llm.ModelUnavailable, match="402"):
        llm.chat_text("hello")
