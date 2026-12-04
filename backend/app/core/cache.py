"""Short-TTL Redis cache for hot chatbot public configuration with fail-soft fallback."""

import json
import logging
from typing import Any

from app.core.config import settings
from app.core.redis_client import get_redis

logger = logging.getLogger(__name__)


def _bot_cfg_key(public_key: str) -> str:
    return f"botcfg:{public_key}"


def get_cached_bot_config(public_key: str) -> dict[str, Any] | None:
    try:
        raw = get_redis().get(_bot_cfg_key(public_key))
        if raw:
            return json.loads(raw)
    except Exception:
        pass
    return None


def set_cached_bot_config(public_key: str, data: dict[str, Any]) -> None:
    ttl = int(settings.hot_config_cache_ttl_seconds or 0)
    if ttl <= 0:
        return
    try:
        get_redis().set(_bot_cfg_key(public_key), json.dumps(data), ex=ttl)
    except Exception:
        pass


def invalidate_bot_config(public_key: str) -> None:
    try:
        get_redis().delete(_bot_cfg_key(public_key))
    except Exception:
        pass
