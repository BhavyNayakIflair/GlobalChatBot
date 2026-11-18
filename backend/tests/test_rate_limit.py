import redis

from app.core.rate_limit import RedisRateLimiter


def test_redis_failure_uses_persistent_memory_fallback(monkeypatch):
    limiter = RedisRateLimiter(limit=1)

    class BrokenRedis:
        def eval(self, *_args):
            raise redis.ConnectionError("redis down")

    monkeypatch.setattr(limiter, "redis", BrokenRedis())

    assert limiter.allow("client") is True
    assert limiter.allow("client") is False
