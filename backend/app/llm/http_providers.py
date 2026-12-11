"""REST adapters (httpx, no vendor SDK). Each adapter maps the unified request onto the vendor wire format and back.
A custom httpx transport can be injected, so contract tests never touch the network."""
from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings
from app.llm.base import LLMRequest, LLMResponse, ProviderError, Usage


def _retry_after(r: httpx.Response) -> float | None:
    v = r.headers.get("retry-after")
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def _raise_for_status(r: httpx.Response) -> None:
    if r.status_code < 400:
        return
    body = r.text[:500]
    ra = _retry_after(r)
    s = r.status_code
    if s in (401, 403):
        raise ProviderError("auth", f"HTTP {s}: {body}", s)
    if s == 429:
        raise ProviderError("rate_limit", f"HTTP 429: {body}", s, ra)
    if s in (408, 504):
        raise ProviderError("timeout", f"HTTP {s}: {body}", s, ra)
    if s >= 500:
        raise ProviderError("server", f"HTTP {s}: {body}", s, ra)
    raise ProviderError("bad_request", f"HTTP {s}: {body}", s)


def _int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


class HttpProvider:
    id = "http"
    label = "HTTP"
    billable = True
    simulated = False

    def __init__(self, base_url: str, api_key: str | None, transport: httpx.BaseTransport | None = None):
        self.base_url, self._key, self._transport = base_url.rstrip("/"), api_key, transport

    def configured(self) -> bool:
        return bool(self.base_url) and bool(self._key)

    # subclasses implement:
    def _build(self, req: LLMRequest) -> tuple[str, dict, dict]: raise NotImplementedError
    def _parse(self, data: dict) -> tuple[str, Usage | None, str | None, str | None]: raise NotImplementedError

    def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.configured():
            raise ProviderError("unavailable", f"provider {self.id} is not configured on the server")
        url, headers, body = self._build(req)
        t0 = time.monotonic()
        try:
            with httpx.Client(timeout=httpx.Timeout(req.timeout_s), transport=self._transport) as c:
                r = c.post(url, headers=headers, json=body)
        except httpx.TimeoutException as e:
            raise ProviderError("timeout", f"request timed out after {req.timeout_s}s ({type(e).__name__})") from None
        except httpx.HTTPError as e:
            raise ProviderError("network", f"{type(e).__name__}: {e}") from None
        _raise_for_status(r)
        try:
            data = r.json()
            text, usage, finish, rid = self._parse(data)
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ProviderError("server", f"unparseable provider response ({type(e).__name__})", r.status_code) from None
        if finish in ("content_filter", "SAFETY", "safety"):
            raise ProviderError("content_filter", f"response blocked by provider safety system ({finish})")
        return LLMResponse(text=text, provider=self.id, model=req.model, latency_ms=int((time.monotonic() - t0) * 1000), usage=usage,
                           finish_reason=finish, request_id=rid or r.headers.get("x-request-id"))


class OpenAIProvider(HttpProvider):
    id, label = "openai", "OpenAI"
    path = "/v1/chat/completions"

    def _build(self, req):
        body: dict[str, Any] = {"model": req.model, "messages": [{"role": m.role, "content": m.content} for m in req.messages], "max_tokens": req.max_tokens}
        if req.temperature is not None: body["temperature"] = req.temperature
        if req.top_p is not None: body["top_p"] = req.top_p
        if req.seed is not None: body["seed"] = req.seed
        if req.json_mode: body["response_format"] = {"type": "json_object"}
        return self.base_url + self.path, {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}, body

    def _parse(self, d):
        ch = d["choices"][0]
        u = d.get("usage")
        usage = Usage(_int(u.get("prompt_tokens")), _int(u.get("completion_tokens"))) if isinstance(u, dict) and _int(u.get("prompt_tokens")) is not None else None
        return ch["message"]["content"] or "", usage, ch.get("finish_reason"), d.get("id")


class OpenAICompatibleProvider(OpenAIProvider):
    id, label = "openai_compatible", "OpenAI-compatible endpoint"

    def __init__(self, base_url, api_key, transport=None):
        super().__init__(base_url, api_key, transport)
        host = (urlparse(self.base_url).hostname or "").lower()
        self.local = host in ("localhost", "127.0.0.1", "::1", "host.docker.internal") or host.endswith(".local")
        self.billable = not self.local  # a local endpoint (vLLM, LM Studio, llama.cpp) costs nothing

    def configured(self):
        return bool(self.base_url)  # key optional for local servers

    def _build(self, req):
        url, h, b = super()._build(req)
        if not self._key:
            h.pop("Authorization")
        return url, h, b


class AnthropicProvider(HttpProvider):
    id, label = "anthropic", "Anthropic"

    def _build(self, req):
        system = "\n\n".join(m.content for m in req.messages if m.role == "system")
        body: dict[str, Any] = {"model": req.model, "max_tokens": req.max_tokens,
                                "messages": [{"role": m.role, "content": m.content} for m in req.messages if m.role != "system"]}
        if system: body["system"] = system
        if req.temperature is not None: body["temperature"] = req.temperature
        if req.top_p is not None: body["top_p"] = req.top_p
        return f"{self.base_url}/v1/messages", {"x-api-key": self._key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"}, body

    def _parse(self, d):
        text = "".join(b.get("text", "") for b in d["content"] if b.get("type") == "text")
        u = d.get("usage")
        usage = Usage(_int(u.get("input_tokens")), _int(u.get("output_tokens"))) if isinstance(u, dict) and _int(u.get("input_tokens")) is not None else None
        return text, usage, d.get("stop_reason"), d.get("id")


class GeminiProvider(HttpProvider):
    id, label = "gemini", "Google Gemini"

    def _build(self, req):
        system = "\n\n".join(m.content for m in req.messages if m.role == "system")
        cfg: dict[str, Any] = {"maxOutputTokens": req.max_tokens}
        if req.temperature is not None: cfg["temperature"] = req.temperature
        if req.top_p is not None: cfg["topP"] = req.top_p
        if req.seed is not None: cfg["seed"] = req.seed
        if req.json_mode: cfg["responseMimeType"] = "application/json"
        body: dict[str, Any] = {"contents": [{"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]} for m in req.messages if m.role != "system"],
                                "generationConfig": cfg}
        if system: body["systemInstruction"] = {"parts": [{"text": system}]}
        # credential travels in a header, never in the URL (URLs end up in logs and exception messages)
        return f"{self.base_url}/v1beta/models/{req.model}:generateContent", {"x-goog-api-key": self._key, "Content-Type": "application/json"}, body

    def _parse(self, d):
        if not d.get("candidates"):
            raise ProviderError("content_filter", f"no candidates returned: {json.dumps(d.get('promptFeedback', {}))[:200]}")
        c = d["candidates"][0]
        text = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []))
        u = d.get("usageMetadata")
        usage = Usage(_int(u.get("promptTokenCount")), _int(u.get("candidatesTokenCount"))) if isinstance(u, dict) and _int(u.get("promptTokenCount")) is not None else None
        return text, usage, c.get("finishReason"), d.get("responseId")


class OllamaProvider(HttpProvider):
    id, label = "ollama", "Ollama (local)"
    billable = False

    def configured(self):
        return bool(self.base_url)

    def _build(self, req):
        opts: dict[str, Any] = {"num_predict": req.max_tokens}
        if req.temperature is not None: opts["temperature"] = req.temperature
        if req.top_p is not None: opts["top_p"] = req.top_p
        if req.seed is not None: opts["seed"] = req.seed
        body: dict[str, Any] = {"model": req.model, "stream": False, "options": opts, "messages": [{"role": m.role, "content": m.content} for m in req.messages]}
        if req.json_mode: body["format"] = "json"
        return f"{self.base_url}/api/chat", {"Content-Type": "application/json"}, body

    def _parse(self, d):
        u_in, u_out = _int(d.get("prompt_eval_count")), _int(d.get("eval_count"))
        return d["message"]["content"], (Usage(u_in, u_out) if u_in is not None and u_out is not None else None), d.get("done_reason"), None
