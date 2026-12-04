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
        try:
            return get_redis()
        except redis.RedisError:
            return None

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
            client = self.redis
            if client is None:
                return self.fallback.allow(key)
            current = client.eval(script, 1, r_key, self.window)
            return int(current) <= self.limit
        except redis.RedisError:
            logger.warning("Redis rate limiter unavailable; using process-local fallback")
            return self.fallback.allow(key)

    def reset(self) -> None:
        try:
            client = self.redis
            if client is not None:
                for key in client.scan_iter(f"{self.prefix}:*"):
                    client.delete(key)
        except redis.RedisError:
            logger.debug("Could not reset Redis rate-limit keys")
        self.fallback.reset()


RateLimiter = InMemoryRateLimiter

# Export a singleton ``limiter`` based on config
if getattr(settings, "redis_url", None):
    limiter = RedisRateLimiter(settings.rate_limit_per_minute)
else:
    limiter = InMemoryRateLimiter(settings.rate_limit_per_minute)


class LoginThrottle:
    """Login rate limit + temporary lockout backed by Redis with in-memory fallback."""

    def __init__(self):
        self._lock = Lock()
        self._failures: dict[str, list[float]] = defaultdict(list)
        self._locked_until: dict[str, float] = {}

    def _keys(self, email: str, ip: str) -> list[str]:
        keys = []
        if email:
            keys.append(f"email:{email.lower().strip()}")
        if ip:
            keys.append(f"ip:{ip.strip()}")
        return keys

    def is_locked(self, email: str, ip: str) -> bool:
        now = time.time()
        for k in self._keys(email, ip):
            try:
                if get_redis().exists(f"auth:lock:{k}"):
                    return True
            except redis.RedisError:
                pass
            with self._lock:
                until = self._locked_until.get(k, 0.0)
                if until > now:
                    return True
                elif k in self._locked_until:
                    del self._locked_until[k]
        return False

    def record_failure(self, email: str, ip: str) -> bool:
        """Record a failed login attempt. Returns True if this attempt triggered a lockout."""
        limit = settings.login_attempts_limit
        window = settings.login_attempt_window
        lockout = settings.login_lockout_seconds
        now = time.time()
        locked_now = False

        for k in self._keys(email, ip):
            used_redis = False
            try:
                r = get_redis()
                att_key = f"auth:attempts:{k}"
                count = r.incr(att_key)
                if count == 1:
                    r.expire(att_key, window)
                if int(count) >= limit:
                    r.set(f"auth:lock:{k}", "1", ex=lockout)
                    locked_now = True
                used_redis = True
            except redis.RedisError:
                pass

            if not used_redis:
                with self._lock:
                    hits = [t for t in self._failures[k] if now - t < window]
                    hits.append(now)
                    self._failures[k] = hits
                    if len(hits) >= limit:
                        self._locked_until[k] = now + lockout
                        locked_now = True
        return locked_now

    def clear(self, email: str, ip: str) -> None:
        for k in self._keys(email, ip):
            try:
                r = get_redis()
                r.delete(f"auth:attempts:{k}", f"auth:lock:{k}")
            except redis.RedisError:
                pass
            with self._lock:
                self._failures.pop(k, None)
                self._locked_until.pop(k, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()
        try:
            r = get_redis()
            for prefix in ("auth:attempts:*", "auth:lock:*"):
                for k in r.scan_iter(prefix):
                    r.delete(k)
        except redis.RedisError:
            pass


login_throttle = LoginThrottle()
