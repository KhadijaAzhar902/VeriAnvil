"""Trust model. A package may execute only if its sha256 is on the committed allowlist (original synthetic fixtures)
or in EXECUTION_TRUSTED_SHA256. There is deliberately no other path: uploads are never executed."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings

ALLOWLIST_FILE = Path(__file__).with_name("trusted_fixtures.json")


@lru_cache
def _bundled() -> dict[str, str]:
    try:
        data = json.loads(ALLOWLIST_FILE.read_text("utf-8"))
    except FileNotFoundError:
        return {}
    return {e["sha256"]: e["slug"] for e in data.get("fixtures", [])}


def trusted_hashes() -> dict[str, str]:
    out = dict(_bundled())
    for h in (get_settings().exec_trusted_sha256 or "").split(","):
        if h.strip():
            out[h.strip().lower()] = "operator-allowlisted"
    return out


def block_reason(sha256: str) -> str | None:
    s = get_settings()
    if not s.exec_enabled:
        return "execution is disabled (EXEC_ENABLED=false)"
    if sha256.lower() not in trusted_hashes():
        return "package is not on the trusted-fixture allowlist; execution of uploaded code is disabled"
    return None
