import logging

import httpx

logger = logging.getLogger(__name__)


def push_lead(config: dict, payload: dict) -> bool:
    """POST the lead as JSON to the configured webhook (CRM, Zapier, Make, n8n, ...)."""
    url = config.get("url")
    if not url:
        return False
    headers = {"X-Webhook-Secret": config["secret"]} if config.get("secret") else {}
    try:
        response = httpx.post(url, json=payload, headers=headers, timeout=10)
        response.raise_for_status()
        return True
    except httpx.HTTPError:
        logger.exception("CRM webhook failed: %s", url)
        return False
