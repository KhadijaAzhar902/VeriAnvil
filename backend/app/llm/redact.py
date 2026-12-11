"""Secret redaction applied to every error message, trace, report and API response that could touch provider data."""
from __future__ import annotations

import re

from app.core.config import get_settings

_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/=]{8,}"), re.compile(r"(?i)((?:x-api-key|x-goog-api-key|api[_-]?key|authorization)\"?\s*[:=]\s*\"?)[^\s\",}]{6,}"),
    re.compile(r"(?i)([?&]key=)[^&\s]+"),
]
MASK = "[REDACTED]"


def configured_secrets() -> list[str]:
    s = get_settings()
    out = []
    for f in ("openai_api_key", "anthropic_api_key", "gemini_api_key", "openai_compat_api_key"):
        v = getattr(s, f)
        if v is not None and len(v.get_secret_value()) >= 6:
            out.append(v.get_secret_value())
    return out


def redact(text: object, extra: list[str] | None = None) -> str:
    t = text if isinstance(text, str) else str(text)
    for secret in sorted([*configured_secrets(), *(extra or [])], key=len, reverse=True):
        if secret:
            t = t.replace(secret, MASK)
    for p in _PATTERNS:
        t = p.sub(lambda m: (m.group(1) if m.groups() else "") + MASK, t)
    return t


def redact_obj(o, extra: list[str] | None = None):
    """Recursively redact strings in JSON-like structures."""
    if isinstance(o, str):
        return redact(o, extra)
    if isinstance(o, dict):
        return {k: redact_obj(v, extra) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [redact_obj(v, extra) for v in o]
    return o
