"""Redis client wrapper used throughout the backend."""

import os
from functools import lru_cache

import redis

from app.core.config import settings


def _resolved_redis_url() -> str | None:
    url = os.getenv("REDIS_URL")
    if url is None:
        url = settings.redis_url
    return (url or "").strip() or None


@lru_cache
def _build_client(url: str) -> redis.Redis:
    return redis.from_url(url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)


def get_redis() -> redis.Redis:
    """Return the shared Redis client, or raise ConnectionError if Redis is disabled."""
    url = _resolved_redis_url()
    if not url:
        raise redis.ConnectionError("REDIS_URL is not configured")
    return _build_client(url)


def is_redis_available() -> bool:
    """Return True if Redis responds to PING."""
    try:
        return bool(get_redis().ping())
    except Exception:
        return False
