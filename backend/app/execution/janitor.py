"""Removes leaked sandbox containers (worker crash, kill -9). Containers also self-destruct via the entrypoint alarm."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.core.config import get_settings
from app.execution.sandbox import LABEL

log = logging.getLogger(__name__)


def sweep_containers(client, grace_s: int = 120, exclude_ids: set[str] | None = None) -> int:
    s = get_settings()
    limit = s.exec_max_timeout_s + grace_s
    removed = 0
    for c in client.containers.list(all=True, filters={"label": f"{LABEL}=1"}):
        if exclude_ids and c.id in exclude_ids:
            continue
        st = c.attrs.get("State", {})
        age = _age(c.attrs.get("Created"))
        done = st.get("Status") in ("exited", "dead", "created")
        if (done and age > 10) or age > limit:
            try:
                c.remove(force=True, v=True)
                removed += 1
            except Exception:  # noqa: BLE001
                log.warning("janitor could not remove %s", c.id)
    return removed


def _age(created: str | None) -> float:
    if not created:
        return 1e9
    try:
        dt = datetime.fromisoformat(created[:26].rstrip("Z") + "+00:00")
    except ValueError:
        return 1e9
    return (datetime.now(timezone.utc) - dt).total_seconds()
