import logging
import time

import httpx

from app.core.safe_http import UnsafeURLError, safe_request
from app.integrations.delivery import (
    DeliveryResult,
    classify_http_exception,
    map_crm_payload,
    serialize_json_body,
    sign_webhook_body,
)

logger = logging.getLogger(__name__)


def deliver_webhook(config: dict, payload: dict, *, timeout: float = 10) -> DeliveryResult:
    """Deliver a webhook or CRM API request with presets, auth, HMAC signature, and typed errors."""
    url = (config.get("url") or "").strip()
    if not url:
        return DeliveryResult(ok=False, error_code="invalid_config", error_message="Webhook URL is not configured")

    crm_type = config.get("crm_type") or "Other"
    mapped_payload, preset_headers = map_crm_payload(crm_type, payload)
    raw_body = serialize_json_body(mapped_payload)

    headers: dict[str, str] = {
        "Content-Type": "application/json",
        **preset_headers,
    }
    if payload.get("event"):
        headers["X-Webhook-Event"] = str(payload["event"])
    if payload.get("event_id"):
        headers["X-Webhook-Id"] = str(payload["event_id"])
    if payload.get("idempotency_key"):
        headers["X-Idempotency-Key"] = str(payload["idempotency_key"])

    auth_token = (config.get("auth_token") or "").strip()
    if auth_token:
        if crm_type == "Zoho CRM":
            headers["Authorization"] = (
                auth_token if auth_token.startswith(("Zoho-oauthtoken ", "Bearer ")) else f"Zoho-oauthtoken {auth_token}"
            )
        elif crm_type == "Pipedrive":
            headers["x-api-token"] = auth_token
        else:
            headers["Authorization"] = (
                auth_token if auth_token.lower().startswith("bearer ") else f"Bearer {auth_token}"
            )

    secret = config.get("secret") or ""
    if secret:
        headers["X-Webhook-Secret"] = secret
        headers["X-Webhook-Signature"] = sign_webhook_body(secret, raw_body)

    started = time.monotonic()
    try:
        response = safe_request("POST", url, content=raw_body, headers=headers, timeout=timeout)
        latency_ms = int((time.monotonic() - started) * 1000)
        return DeliveryResult(
            ok=True,
            status_code=response.status_code,
            latency_ms=latency_ms,
            response_preview=(response.text or "")[:300],
        )
    except (httpx.HTTPError, UnsafeURLError, ValueError) as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        error_code, error_message, status_code = classify_http_exception(exc, url)
        logger.warning("CRM webhook delivery failed (%s): %s", error_code, error_message)
        return DeliveryResult(
            ok=False,
            status_code=status_code,
            latency_ms=latency_ms,
            error_code=error_code,
            error_message=error_message,
        )


def push_lead(config: dict, payload: dict) -> bool:
    """POST the lead as JSON to the configured webhook (CRM, Zapier, Make, n8n, ...)."""
    url = config.get("url")
    if not url:
        return False
    headers = {"X-Webhook-Secret": config["secret"]} if config.get("secret") else {}
    try:
        safe_request("POST", url, json=payload, headers=headers, timeout=10)
        return True
    except (httpx.HTTPError, UnsafeURLError):
        logger.exception("CRM webhook delivery failed")
        return False
