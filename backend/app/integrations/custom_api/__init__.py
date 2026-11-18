import json
import logging
import re

import httpx

from app.core.safe_http import UnsafeURLError, safe_request

logger = logging.getLogger(__name__)

MAX_RESPONSE_CHARS = 4000


def tool_name(config: dict) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", config.get("tool_name") or "custom_api")[:64]


def _as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return {}
    return {}


def tool_parameters(config: dict) -> dict:
    return _as_dict(config.get("parameters")) or {"type": "object", "properties": {}}


def call_api(config: dict, arguments: dict) -> dict:
    method = (config.get("method") or "GET").upper()
    headers = _as_dict(config.get("headers"))
    try:
        response = safe_request(
            method,
            config["url"],
            params=arguments if method == "GET" else None,
            json=arguments if method != "GET" else None,
            headers=headers,
            timeout=15,
        )
    except (httpx.HTTPError, UnsafeURLError, KeyError) as exc:
        logger.warning("Custom API tool %s failed (%s)", tool_name(config), type(exc).__name__)
        return {"ok": False, "error": "The service is unavailable right now."}
    return {"ok": True, "data": response.text[:MAX_RESPONSE_CHARS]}
