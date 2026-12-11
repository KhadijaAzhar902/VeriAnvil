"""Resource governor: leases on slots / CPU / memory shared by every exec worker (Redis) so capacity is configurable and
remote workers can be added later. If capacity is unavailable the job is deferred (not failed, not counted as a retry)."""
from __future__ import annotations

import threading
import time
import uuid
from typing import Protocol

from app.core.config import get_settings

LEASE_TTL = 3600

_LUA = """
local now=tonumber(ARGV[1]); local ttl=tonumber(ARGV[2])
local slots=tonumber(ARGV[3]); local cpu=tonumber(ARGV[4]); local mem=tonumber(ARGV[5])
local rc=tonumber(ARGV[6]); local rm=tonumber(ARGV[7]); local id=ARGV[8]
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
local used_c=0; local used_m=0; local n=0
for _,m in ipairs(redis.call('ZRANGE', KEYS[1], 0, -1)) do
  local c,mm=string.match(m,'^[^:]+:(%d+):(%d+)$'); used_c=used_c+tonumber(c); used_m=used_m+tonumber(mm); n=n+1
end
if n+1>slots or used_c+rc>cpu or used_m+rm>mem then return 0 end
redis.call('ZADD', KEYS[1], now+ttl, id..':'..rc..':'..rm)
return 1
"""


class Governor(Protocol):
    def acquire(self, lease_id: str, cpu_milli: int, mem_mb: int) -> bool: ...
    def release(self, lease_id: str) -> None: ...
    def usage(self) -> dict: ...


def limits() -> dict:
    s = get_settings()
    return {"slots": s.exec_max_concurrent, "cpu_milli": int(s.exec_total_cpus * 1000), "mem_mb": s.exec_total_memory_mb}


class LocalGovernor:
    def __init__(self, slots: int, cpu_milli: int, mem_mb: int):
        self.lim = {"slots": slots, "cpu_milli": cpu_milli, "mem_mb": mem_mb}
        self._l: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    def acquire(self, lease_id, cpu_milli, mem_mb) -> bool:
        with self._lock:
            if (len(self._l) + 1 > self.lim["slots"] or sum(c for c, _ in self._l.values()) + cpu_milli > self.lim["cpu_milli"]
                    or sum(m for _, m in self._l.values()) + mem_mb > self.lim["mem_mb"]):
                return False
            self._l[lease_id] = (cpu_milli, mem_mb)
            return True

    def release(self, lease_id) -> None:
        with self._lock:
            self._l.pop(lease_id, None)

    def usage(self) -> dict:
        with self._lock:
            return {"slots": len(self._l), "cpu_milli": sum(c for c, _ in self._l.values()), "mem_mb": sum(m for _, m in self._l.values()), "limits": self.lim}


class RedisGovernor:
    KEY = "evalforge:exec:leases"

    def __init__(self, client=None):
        import redis
        self.r = client or redis.Redis.from_url(get_settings().redis_url)
        self._script = self.r.register_script(_LUA)

    def acquire(self, lease_id, cpu_milli, mem_mb) -> bool:
        lim = limits()
        return bool(self._script(keys=[self.KEY], args=[time.time(), LEASE_TTL, lim["slots"], lim["cpu_milli"], lim["mem_mb"], cpu_milli, mem_mb, lease_id]))

    def release(self, lease_id) -> None:
        for m in self.r.zrange(self.KEY, 0, -1):
            if m.decode().startswith(lease_id + ":"):
                self.r.zrem(self.KEY, m)

    def usage(self) -> dict:
        self.r.zremrangebyscore(self.KEY, "-inf", time.time())
        c = m = n = 0
        for x in self.r.zrange(self.KEY, 0, -1):
            _, cc, mm = x.decode().rsplit(":", 2)
            c, m, n = c + int(cc), m + int(mm), n + 1
        return {"slots": n, "cpu_milli": c, "mem_mb": m, "limits": limits()}


def new_lease_id() -> str:
    return uuid.uuid4().hex
