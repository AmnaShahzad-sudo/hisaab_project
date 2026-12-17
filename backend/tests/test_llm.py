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

    monkeypatch.setattr(llm, "CHAIN", ["ollama"])
    monkeypatch.setattr(llm, "urlopen", fake_urlopen)

    assert llm.chat_json("system", "question") == {"sql": None}
    assert [c.full_url for c in calls] == [llm.OLLAMA_URL]
    assert json.loads(calls[0].data)["format"] == "json"


def test_ollama_not_running_gives_a_helpful_message(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(llm, "CHAIN", ["ollama"])
    monkeypatch.setattr(llm, "urlopen", refuse)

    with pytest.raises(llm.ModelUnavailable):
        llm.chat_text("hello")
    assert "Ollama" in llm.unavailable_message()


ANSWERS = {
    "groq": b'{"choices":[{"message":{"content":"from groq"}}]}',
    "openrouter": b'{"choices":[{"message":{"content":"from openrouter"}}]}',
    "ollama": b'{"message":{"content":"from ollama"}}',
}


def _providers(monkeypatch, chain, down):
    """Fake all three providers; the ones in `down` refuse. Returns the calls."""
    urls = {llm.GROQ_URL: "groq", llm.OPENROUTER_URL: "openrouter", llm.OLLAMA_URL: "ollama"}
    calls = []

    def fake_urlopen(request, timeout):
        provider = urls[request.full_url]
        calls.append(provider)
        assert json.loads(request.data)["model"] == llm.MODELS[provider]
        if provider != "ollama":
            assert request.get_header("Authorization") == f"Bearer {provider}-key"
        if provider in down:
            raise HTTPError(request.full_url, 429, "Limit", {}, io.BytesIO(b"{}"))
        return FakeResponse(ANSWERS[provider])

    monkeypatch.setattr(llm, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(llm, "OPENROUTER_API_KEY", "openrouter-key")
    monkeypatch.setattr(llm, "CHAIN", chain)
    monkeypatch.setattr(llm, "urlopen", fake_urlopen)
    return calls


@pytest.mark.parametrize(
    "down, answered_by",
    [([], "groq"), (["groq"], "openrouter"), (["groq", "openrouter"], "ollama")],
)
def test_providers_are_tried_in_order(monkeypatch, down, answered_by):
    order = ["groq", "openrouter", "ollama"]
    calls = _providers(monkeypatch, order, down)
    assert llm.chat_text("hello") == f"from {answered_by}"
    assert calls == order[: len(down) + 1]


def test_no_fallback_when_one_provider_is_chosen(monkeypatch):
    calls = _providers(monkeypatch, ["groq"], ["groq"])
    with pytest.raises(llm.ModelUnavailable, match="Groq returned HTTP 429"):
        llm.chat_text("hello")
    assert calls == ["groq"]


def test_provider_chain_skips_missing_keys():
    assert llm.provider_chain("", "g", "o") == ["groq", "openrouter", "ollama"]
    assert llm.provider_chain("", "g", "") == ["groq", "ollama"]
    assert llm.provider_chain("", "", "o") == ["openrouter", "ollama"]
    assert llm.provider_chain("", "", "") == ["ollama"]
    assert llm.provider_chain("ollama", "g", "o") == ["ollama"]
    with pytest.raises(RuntimeError):
        llm.provider_chain("grok", "g", "o")
