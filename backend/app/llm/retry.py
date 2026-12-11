"""Bounded retries with backoff; honours Retry-After (capped). Only transient error kinds are retried."""
from __future__ import annotations

import time
from dataclasses import replace
from typing import Callable

from app.llm.base import LLMRequest, LLMResponse, Provider, ProviderError


def call_with_retry(provider: Provider, req: LLMRequest, max_retries: int, max_wait_s: float = 20.0,
                    sleep: Callable[[float], None] = time.sleep) -> tuple[LLMResponse, list[dict]]:
    """Returns (response, events). Raises ProviderError (with .events and .attempts) when retries are exhausted or the error is permanent."""
    events: list[dict] = []
    for attempt in range(max_retries + 1):
        try:
            resp = provider.complete(replace(req, attempt=attempt))
            resp.attempts = attempt + 1
            return resp, events
        except ProviderError as e:
            ev = {"attempt": attempt, "kind": e.kind, "status": e.status, "message": e.message[:200]}
            events.append(ev)
            if not e.retryable or attempt >= max_retries:
                e.events, e.attempts = events, attempt + 1  # type: ignore[attr-defined]
                raise
            wait = min(max_wait_s, max(e.retry_after or 0.0, min(2.0 ** attempt, max_wait_s)))
            ev["wait_s"] = round(wait, 2)
            sleep(wait)
    raise AssertionError("unreachable")
