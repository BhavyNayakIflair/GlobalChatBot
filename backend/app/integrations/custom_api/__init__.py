import json
import logging
import re
import time

import httpx

from app.core.safe_http import UnsafeURLError, safe_request
from app.integrations.delivery import DeliveryResult, classify_http_exception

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


def call_api_detailed(config: dict, arguments: dict) -> DeliveryResult:
    method = (config.get("method") or "GET").upper()
    headers = _as_dict(config.get("headers"))
    url = (config.get("url") or "").strip()
    if not url:
        return DeliveryResult(ok=False, error_code="invalid_config", error_message="Endpoint URL is not configured")
    started = time.monotonic()
    try:
        response = safe_request(
            method,
            url,
            params=arguments if method == "GET" else None,
            json=arguments if method != "GET" else None,
            headers=headers,
            timeout=15,
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        return DeliveryResult(
            ok=True,
            status_code=response.status_code,
            latency_ms=latency_ms,
            response_preview=response.text[:MAX_RESPONSE_CHARS],
        )
    except (httpx.HTTPError, UnsafeURLError, KeyError, ValueError) as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        error_code, error_message, status_code = classify_http_exception(exc, url)
        logger.warning("Custom API tool %s failed (%s): %s", tool_name(config), error_code, error_message)
        return DeliveryResult(
            ok=False,
            status_code=status_code,
            latency_ms=latency_ms,
            error_code=error_code,
            error_message=error_message,
        )


def call_api(config: dict, arguments: dict) -> dict:
    result = call_api_detailed(config, arguments)
    if not result.ok:
        return {"ok": False, "error": result.error_message or "The service is unavailable right now."}
    return {"ok": True, "data": result.response_preview}
