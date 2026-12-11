"""Per-provider concurrency limiter (Redis, shared by all eval workers). Keeps provider rate limits from being stampeded."""
from __future__ import annotations

import threading
import time

from app.core.config import get_settings

_LUA = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', tonumber(ARGV[1]))
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then return 0 end
redis.call('ZADD', KEYS[1], tonumber(ARGV[1]) + tonumber(ARGV[2]), ARGV[4])
return 1
"""


class LocalLimiter:
    def __init__(self, limit: int):
        self.limit, self._l, self._lock = limit, {}, threading.Lock()

    def acquire(self, provider: str, lease: str) -> bool:
        with self._lock:
            s = self._l.setdefault(provider, set())
            if len(s) >= self.limit:
                return False
            s.add(lease)
            return True

    def release(self, provider: str, lease: str) -> None:
        with self._lock:
            self._l.get(provider, set()).discard(lease)


class RedisLimiter:
    def __init__(self, client=None, key_prefix: str = "evalforge:llm:"):
        import redis
        self.r = client or redis.Redis.from_url(get_settings().redis_url)
        self.prefix, self._s = key_prefix, None
        self._script = self.r.register_script(_LUA)

    def acquire(self, provider: str, lease: str) -> bool:
        return bool(self._script(keys=[self.prefix + provider], args=[time.time(), 600, get_settings().llm_max_concurrent_per_provider, lease]))

    def release(self, provider: str, lease: str) -> None:
        self.r.zrem(self.prefix + provider, lease)
