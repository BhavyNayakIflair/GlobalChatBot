# Redis client wrapper used throughout the backend.
# Uses a simple connection pool; the client is shared globally.

import os
import redis

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
client = redis.from_url(REDIS_URL, decode_responses=True)

def get_redis() -> redis.Redis:
    """Return the global Redis client.
    The client is created on module import and reused.
    """
    return client
