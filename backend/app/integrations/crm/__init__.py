import logging

import httpx

from app.core.safe_http import UnsafeURLError, safe_request

logger = logging.getLogger(__name__)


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
