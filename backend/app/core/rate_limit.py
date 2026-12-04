"""Rate limiting utilities.

Provides an in‑memory sliding‑window limiter (fallback) and a Redis‑backed implementation.
The module exports a ``limiter`` instance based on configuration.
"""

import time
import logging
from collections import defaultdict
from threading import Lock

import redis

from app.core.config import settings
from app.core.redis_client import get_redis

logger = logging.getLogger(__name__)


class InMemoryRateLimiter:
    """Thread‑safe in‑memory sliding‑window limiter.
    Keeps a list of request timestamps per key and discards old entries.
    """

    def __init__(self, limit: int, window_seconds: int = 60):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            hits = self._hits[key]
            # drop timestamps older than the window
            hits = [t for t in hits if now - t < self.window]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False
            hits.append(now)
            self._hits[key] = hits
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisRateLimiter:
    """Redis‑backed rate limiter.
    Uses a Lua script for atomic increment and expiry.
    Each key is stored as ``rate:{key}`` with a TTL equal to the window.
    """

    def __init__(self, limit: int, window_seconds: int = 60):
        self._limit = limit
        self.window = window_seconds
        self.prefix = "rate"
        self.fallback = InMemoryRateLimiter(limit, window_seconds)
        self._redis_override = None

    @property
    def limit(self) -> int:
        return self._limit

    @limit.setter
    def limit(self, value: int) -> None:
        self._limit = value
        self.fallback.limit = value

    @property
    def redis(self):
        if self._redis_override is not None:
            return self._redis_override
        return get_redis()

    @redis.setter
    def redis(self, value) -> None:
        self._redis_override = value

    def _redis_key(self, key: str) -> str:
        return f"{self.prefix}:{key}"

    def allow(self, key: str) -> bool:
        r_key = self._redis_key(key)
        script = (
            "local current = redis.call('INCR', KEYS[1])\n"
            "if tonumber(current) == 1 then\n"
            "  redis.call('EXPIRE', KEYS[1], ARGV[1])\n"
            "end\n"
            "return current"
        )
        try:
            current = self.redis.eval(script, 1, r_key, self.window)
            return int(current) <= self.limit
        except redis.RedisError:
            logger.warning("Redis rate limiter unavailable; using process-local fallback")
            return self.fallback.allow(key)

    def reset(self) -> None:
        try:
            for key in self.redis.scan_iter(f"{self.prefix}:*"):
                self.redis.delete(key)
        except redis.RedisError:
            logger.debug("Could not reset Redis rate-limit keys")
        self.fallback.reset()


RateLimiter = InMemoryRateLimiter

# Export a singleton ``limiter`` based on config
if getattr(settings, "redis_url", None):
    limiter = RedisRateLimiter(settings.rate_limit_per_minute)
else:
    limiter = InMemoryRateLimiter(settings.rate_limit_per_minute)
