# Simple background job scheduler using Redis.
# Jobs are stored as JSON strings in a Redis list "jobs:{name}".
# A separate worker process can pop them and execute the corresponding function.

import json
from typing import Any, Callable, Dict

from app.core.redis_client import get_redis


def schedule_job(name: str, payload: Dict[str, Any] | None = None) -> None:
    """Enqueue a job with the given name.
    * ``name`` – identifier for the job type (e.g., "reindex_embeddings").
    * ``payload`` – optional JSON‑serialisable data passed to the worker.
    """
    r = get_redis()
    key = f"jobs:{name}"
    r.rpush(key, json.dumps(payload or {}))

# Example worker registration (placeholder).
# In production you would run a separate process that imports this module,
# listens on the Redis list, deserialises the payload and calls the appropriate function.

_WORKERS: dict[str, Callable[[Dict[str, Any]], None]] = {}


def register_worker(name: str, fn: Callable[[Dict[str, Any]], None]) -> None:
    """Register a callable to handle jobs of a given name.
    The actual worker process should import this registry and loop over ``rpop``.
    """
    _WORKERS[name] = fn

# No‑op default worker for safety – logs if a job is scheduled without a handler.
def _default_worker(payload: Dict[str, Any]):
    import logging
    logger = logging.getLogger(__name__)
    logger.warning("Received unregistered background job with payload %s", payload)

register_worker("default", _default_worker)
