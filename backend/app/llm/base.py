"""Unified provider contract: LLMRequest -> LLMResponse, or a typed ProviderError."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.llm.redact import redact

ERR_KINDS = ("auth", "rate_limit", "timeout", "server", "network", "bad_request", "content_filter", "unsupported", "billing_blocked", "unavailable")
RETRYABLE = {"rate_limit", "timeout", "server", "network"}


class ProviderError(Exception):
    def __init__(self, kind: str, message: str, status: int | None = None, retry_after: float | None = None):
        assert kind in ERR_KINDS, kind
        self.kind, self.status, self.retry_after = kind, status, retry_after
        self.message = redact(message)[:600]
        super().__init__(f"{kind}: {self.message}")

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


@dataclass
class Message:
    role: str  # system | user | assistant
    content: str


@dataclass
class LLMRequest:
    model: str
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int = 2048
    top_p: float | None = None
    seed: int | None = None
    json_mode: bool = False          # ask the provider for a JSON object (best effort; always re-validated by us)
    timeout_s: float = 60.0
    attempt: int = 0                 # 0-based retry attempt (lets the deterministic mock simulate transient failures)
    trial_key: str = ""              # stable id for deterministic mock behaviour
    metadata: dict[str, Any] = field(default_factory=dict)

    def public(self) -> dict:
        return {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens, "top_p": self.top_p, "seed": self.seed,
                "json_mode": self.json_mode, "timeout_s": self.timeout_s}


@dataclass
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None

    @property
    def total(self) -> int | None:
        return None if self.input_tokens is None or self.output_tokens is None else self.input_tokens + self.output_tokens


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    latency_ms: int
    usage: Usage | None = None       # None = the provider did not report usage (never guessed)
    finish_reason: str | None = None
    request_id: str | None = None
    simulated: bool = False          # True for the mock provider
    attempts: int = 1


class Provider(Protocol):
    id: str
    label: str
    billable: bool
    simulated: bool

    def complete(self, req: LLMRequest) -> LLMResponse: ...
    def configured(self) -> bool: ...
