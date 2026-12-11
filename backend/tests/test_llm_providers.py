"""Provider contract tests. Every HTTP adapter is exercised through httpx.MockTransport: no network, no credentials, no cost."""
import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import get_settings
from app.llm import registry
from app.llm.base import LLMRequest, Message, ProviderError
from app.llm.http_providers import AnthropicProvider, GeminiProvider, OllamaProvider, OpenAICompatibleProvider, OpenAIProvider
from app.llm.mock import MODELS, MockProvider
from app.llm.redact import redact, redact_obj
from app.llm.retry import call_with_retry

KEY = "sk-secret-ABCDEF0123456789"


def req(**kw):
    return LLMRequest(model="m1", messages=[Message("system", "SYS"), Message("user", "hello")], temperature=0.2, max_tokens=64, top_p=0.9, seed=7, json_mode=True, timeout_s=5, **kw)


def transport(status=200, body=None, headers=None, capture=None, exc=None):
    def handler(request: httpx.Request):
        if capture is not None:
            capture.append(request)
        if exc:
            raise exc
        return httpx.Response(status, json=body if body is not None else {}, headers=headers or {})
    return httpx.MockTransport(handler)


OK = {
    "openai": (lambda t: OpenAIProvider("https://api.openai.example", KEY, t), {"id": "r1", "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 11, "completion_tokens": 3}}),
    "compat": (lambda t: OpenAICompatibleProvider("https://llm.example/", KEY, t), {"id": "r1", "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 11, "completion_tokens": 3}}),
    "anthropic": (lambda t: AnthropicProvider("https://api.anthropic.example", KEY, t), {"id": "r1", "content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn", "usage": {"input_tokens": 11, "output_tokens": 3}}),
    "gemini": (lambda t: GeminiProvider("https://gemini.example", KEY, t), {"responseId": "r1", "candidates": [{"content": {"parts": [{"text": "hi"}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 3}}),
    "ollama": (lambda t: OllamaProvider("http://127.0.0.1:11434", None, t), {"message": {"content": "hi"}, "done_reason": "stop", "prompt_eval_count": 11, "eval_count": 3}),
}


@pytest.mark.parametrize("name", OK)
def test_success_maps_text_usage_and_finish(name):
    mk, body = OK[name]
    r = mk(transport(body=body)).complete(req())
    assert r.text == "hi" and r.usage.input_tokens == 11 and r.usage.output_tokens == 3 and r.usage.total == 14 and r.latency_ms >= 0 and r.simulated is False


@pytest.mark.parametrize("name", OK)
def test_request_wire_format_and_credentials_in_headers_only(name):
    cap = []
    mk, body = OK[name]
    mk(transport(body=body, capture=cap)).complete(req())
    r = cap[0]
    sent = json.loads(r.content)
    assert KEY not in str(r.url) and KEY not in r.content.decode()  # never in the URL or body
    if name == "openai" or name == "compat":
        assert r.url.path == "/v1/chat/completions" and r.headers["authorization"] == f"Bearer {KEY}" and sent["messages"][0] == {"role": "system", "content": "SYS"}
        assert sent["temperature"] == 0.2 and sent["max_tokens"] == 64 and sent["seed"] == 7 and sent["response_format"] == {"type": "json_object"}
    if name == "anthropic":
        assert r.url.path == "/v1/messages" and r.headers["x-api-key"] == KEY and r.headers["anthropic-version"] and sent["system"] == "SYS" and all(m["role"] != "system" for m in sent["messages"]) and sent["max_tokens"] == 64
    if name == "gemini":
        assert r.url.path == "/v1beta/models/m1:generateContent" and r.headers["x-goog-api-key"] == KEY and sent["systemInstruction"]["parts"][0]["text"] == "SYS"
        assert sent["generationConfig"] == {"maxOutputTokens": 64, "temperature": 0.2, "topP": 0.9, "seed": 7, "responseMimeType": "application/json"}
    if name == "ollama":
        assert r.url.path == "/api/chat" and sent["stream"] is False and sent["options"]["num_predict"] == 64 and sent["format"] == "json" and "authorization" not in r.headers


@pytest.mark.parametrize("name", OK)
@pytest.mark.parametrize("status,kind,retryable", [(401, "auth", False), (403, "auth", False), (429, "rate_limit", True), (500, "server", True), (503, "server", True), (504, "timeout", True), (400, "bad_request", False)])
def test_http_errors_map_to_typed_errors(name, status, kind, retryable):
    mk, _ = OK[name]
    with pytest.raises(ProviderError) as e:
        mk(transport(status=status, body={"error": f"boom {KEY}"}, headers={"retry-after": "2"} if status == 429 else {})).complete(req())
    assert e.value.kind == kind and e.value.retryable is retryable and KEY not in e.value.message and KEY not in str(e.value)
    if status == 429:
        assert e.value.retry_after == 2.0


@pytest.mark.parametrize("name", OK)
def test_timeouts_network_errors_and_garbage_bodies(name):
    mk, _ = OK[name]
    with pytest.raises(ProviderError) as e:
        mk(transport(exc=httpx.ReadTimeout("slow"))).complete(req())
    assert e.value.kind == "timeout"
    with pytest.raises(ProviderError) as e:
        mk(transport(exc=httpx.ConnectError(f"cannot reach with {KEY}"))).complete(req())
    assert e.value.kind == "network" and KEY not in e.value.message
    with pytest.raises(ProviderError) as e:
        mk(transport(body={"unexpected": "shape"})).complete(req())
    assert e.value.kind in ("server", "content_filter")
    with pytest.raises(ProviderError) as e:  # non-JSON body
        mk(httpx.MockTransport(lambda r: httpx.Response(200, text="<html>gateway</html>"))).complete(req())
    assert e.value.kind == "server"


@pytest.mark.parametrize("name", OK)
def test_missing_usage_is_none_never_guessed(name):
    mk, body = OK[name]
    body = json.loads(json.dumps(body))
    for k in ("usage", "usageMetadata"):
        body.pop(k, None)
    body.pop("prompt_eval_count", None), body.pop("eval_count", None)
    assert mk(transport(body=body)).complete(req()).usage is None


def test_safety_blocks_are_content_filter_errors():
    g = GeminiProvider("https://g.example", KEY, transport(body={"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(ProviderError) as e:
        g.complete(req())
    assert e.value.kind == "content_filter" and not e.value.retryable
    o = OpenAIProvider("https://o.example", KEY, transport(body={"choices": [{"message": {"content": ""}, "finish_reason": "content_filter"}]}))
    with pytest.raises(ProviderError) as e:
        o.complete(req())
    assert e.value.kind == "content_filter"


def test_unconfigured_provider_is_unavailable_and_openai_compatible_locality():
    with pytest.raises(ProviderError) as e:
        OpenAIProvider("https://x", None).complete(req())
    assert e.value.kind == "unavailable"
    assert OpenAICompatibleProvider("http://localhost:1234", None).billable is False and OpenAICompatibleProvider("http://127.0.0.1:8000", None).configured()
    assert OpenAICompatibleProvider("https://api.together.example", "k").billable is True
    cap = []
    OpenAICompatibleProvider("http://localhost:1234", None, transport(body=OK["compat"][1], capture=cap)).complete(req())
    assert "authorization" not in cap[0].headers  # keyless local endpoints send no auth header


# ---- mock provider ---------------------------------------------------------------------------------------------------
def mreq(model, task="fizzbuzz", trial=0, attempt=0, fmt="json_files"):
    sysm = "FORMAT: json_files" if fmt == "json_files" else "FORMAT: fenced_code"
    return LLMRequest(model=model, messages=[Message("system", sysm), Message("user", f"TASK_ID: {task}\nsolve")], metadata={"trial_index": trial}, trial_key=f"{task}:{model}:{trial}", attempt=attempt)


def test_mock_is_deterministic_and_flagged_simulated():
    p = MockProvider()
    a, b = p.complete(mreq("mock-expert")), p.complete(mreq("mock-expert"))
    assert a.text == b.text and a.latency_ms == b.latency_ms and a.simulated and a.provider == "mock" and a.usage.input_tokens > 0
    assert json.loads(a.text)["files"]["solution.py"].startswith("def fizzbuzz")
    assert p.complete(mreq("mock-expert", fmt="fenced")).text.count("```python") == 1


@pytest.mark.parametrize("model,kind,attempt", [("mock-outage", "server", 0), ("mock-timeout", "timeout", 0), ("mock-auth", "auth", 0), ("mock-ratelimit", "rate_limit", 1)])
def test_mock_failure_modes(model, kind, attempt):
    with pytest.raises(ProviderError) as e:
        MockProvider().complete(mreq(model, attempt=attempt))
    assert e.value.kind == kind
    assert MockProvider().complete(mreq("mock-ratelimit", attempt=2)).text


def test_mock_unknown_model_and_all_models_respond():
    with pytest.raises(ProviderError):
        MockProvider().complete(mreq("gpt-9000"))
    for m in MODELS:
        if m not in ("mock-outage", "mock-timeout", "mock-auth", "mock-judge") and m != "mock-ratelimit":
            assert MockProvider().complete(mreq(m, task="slugify")).text


# ---- retry -------------------------------------------------------------------------------------------------------------
class Scripted:
    id, label, billable, simulated = "scripted", "s", False, False

    def __init__(self, errors):
        self.errors, self.calls = list(errors), []

    def configured(self): return True

    def complete(self, r):
        self.calls.append(r.attempt)
        if self.errors:
            e = self.errors.pop(0)
            if e:
                raise e
        from app.llm.base import LLMResponse
        return LLMResponse(text="ok", provider="scripted", model=r.model, latency_ms=1)


def test_retry_backoff_retry_after_and_bounds():
    waits = []
    p = Scripted([ProviderError("rate_limit", "x", 429, retry_after=7.0), ProviderError("server", "y", 500), None])
    resp, ev = call_with_retry(p, req(), 3, 20.0, waits.append)
    assert resp.text == "ok" and resp.attempts == 3 and p.calls == [0, 1, 2] and waits == [7.0, 2.0] and [e["kind"] for e in ev] == ["rate_limit", "server"]
    waits.clear()
    p = Scripted([ProviderError("rate_limit", "x", 429, retry_after=999)] * 2 + [None])
    call_with_retry(p, req(), 3, 5.0, waits.append)
    assert waits == [5.0, 5.0]  # Retry-After is capped
    p = Scripted([ProviderError("server", "x", 500)] * 10)
    with pytest.raises(ProviderError) as e:
        call_with_retry(p, req(), 2, 20.0, lambda s: None)
    assert len(p.calls) == 3 and e.value.attempts == 3 and len(e.value.events) == 3
    p = Scripted([ProviderError("auth", "x", 401), None])
    with pytest.raises(ProviderError):
        call_with_retry(p, req(), 3, 20.0, lambda s: None)
    assert p.calls == [0]  # permanent errors are never retried


# ---- registry / billable gate -------------------------------------------------------------------------------------------
def test_billable_gate_matrix(monkeypatch):
    s = get_settings()
    assert registry.block_reason("mock", False) is None
    assert "not configured" in registry.block_reason("openai", True)
    monkeypatch.setattr(s, "openai_api_key", SecretStr(KEY))
    assert "disabled" in registry.block_reason("openai", True)
    monkeypatch.setattr(s, "llm_billable_enabled", True)
    assert "not explicitly approved" in registry.block_reason("openai", False)
    assert registry.block_reason("openai", True) is None
    monkeypatch.setattr(s, "ollama_base_url", "http://127.0.0.1:11434")
    monkeypatch.setattr(s, "llm_billable_enabled", False)
    assert registry.block_reason("ollama", False) is None  # local models cost nothing
    assert "unknown provider" in registry.block_reason("nope", True)


def test_catalog_never_exposes_credentials(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", SecretStr(KEY))
    blob = json.dumps(registry.catalog())
    assert KEY not in blob and "ABCDEF0123456789" not in blob
    assert next(c for c in registry.catalog() if c["id"] == "anthropic")["configured"] is True


# ---- redaction ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [f"key {KEY}", "Authorization: Bearer abcdefghijklmnop1234", "x-api-key: abcdefgh12345678", "https://x?key=AIzaSyA1234567890abcdefghijklmn&a=1",
                                  "sk-ant-api03-ABCDEFGHIJKLMNOP", '{"api_key": "supersecretvalue99"}'])
def test_redaction_patterns(text):
    out = redact(text)
    assert "[REDACTED]" in out and not any(s in out for s in (KEY, "abcdefghijklmnop1234", "abcdefgh12345678", "AIzaSyA1234567890", "ABCDEFGHIJKLMNOP", "supersecretvalue99"))


def test_redaction_uses_configured_secrets_and_recurses(monkeypatch):
    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("plainlookingsecret"))
    o = redact_obj({"a": ["x plainlookingsecret y", {"b": "plainlookingsecret"}], "n": 3})
    assert json.dumps(o).count("plainlookingsecret") == 0 and o["n"] == 3
    assert redact("harmless text 123") == "harmless text 123"
