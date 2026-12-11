"""Provider registry: configuration from settings, availability, and the billable-call gate."""
from __future__ import annotations

from typing import Callable

from app.core.config import get_settings
from app.llm.base import Provider, ProviderError
from app.llm.http_providers import AnthropicProvider, GeminiProvider, OllamaProvider, OpenAICompatibleProvider, OpenAIProvider
from app.llm.mock import MODELS as MOCK_MODELS, MockProvider

_OVERRIDES: dict[str, Provider] = {}  # tests inject providers (e.g. with an httpx.MockTransport)
SUGGESTED = {
    "openai": ["gpt-4o-mini", "gpt-4o"], "anthropic": ["claude-haiku-5-5", "claude-sonnet-5-5"], "gemini": ["gemini-2.0-flash"],
    "openai_compatible": [], "ollama": ["llama3.1:8b", "qwen2.5-coder:7b"], "mock": sorted(MOCK_MODELS),
}


def _secret(v) -> str | None:
    return v.get_secret_value() if v is not None else None


def build(pid: str) -> Provider:
    if pid in _OVERRIDES:
        return _OVERRIDES[pid]
    s = get_settings()
    if pid == "mock":
        return MockProvider()
    if pid == "openai":
        return OpenAIProvider(s.openai_base_url, _secret(s.openai_api_key))
    if pid == "anthropic":
        return AnthropicProvider(s.anthropic_base_url, _secret(s.anthropic_api_key))
    if pid == "gemini":
        return GeminiProvider(s.gemini_base_url, _secret(s.gemini_api_key))
    if pid == "openai_compatible":
        return OpenAICompatibleProvider(s.openai_compat_base_url, _secret(s.openai_compat_api_key))
    if pid == "ollama":
        return OllamaProvider(s.ollama_base_url, None)
    raise ProviderError("unsupported", f"unknown provider '{pid}'")


PROVIDER_IDS = ["mock", "ollama", "openai_compatible", "openai", "anthropic", "gemini"]


def block_reason(pid: str, approved: bool) -> str | None:
    """None when a call may be made. External providers are billable: refused unless the operator enabled them on the server
    (LLM_BILLABLE_ENABLED) AND this run was explicitly approved. Mock and local providers are always allowed."""
    try:
        p = build(pid)
    except ProviderError as e:
        return e.message
    if not p.configured():
        return f"provider '{pid}' is not configured on the server"
    if p.billable:
        if not get_settings().llm_billable_enabled:
            return f"'{pid}' is a billable provider and billable calls are disabled (LLM_BILLABLE_ENABLED=false)"
        if not approved:
            return f"'{pid}' is a billable provider: this run was not explicitly approved for billable calls"
    return None


def catalog() -> list[dict]:
    out = []
    for pid in PROVIDER_IDS:
        p = build(pid)
        why = block_reason(pid, approved=True)
        out.append({"id": pid, "label": p.label, "configured": p.configured(), "billable": p.billable, "simulated": p.simulated,
                    "local": not p.billable, "available": why is None, "blocked_reason": why, "suggested_models": SUGGESTED.get(pid, []),
                    "model_notes": MOCK_MODELS if pid == "mock" else None})
    return out
