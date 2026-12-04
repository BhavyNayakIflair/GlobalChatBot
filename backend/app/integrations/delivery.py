"""Shared delivery result, error classification, HMAC signing, and CRM payload mapping."""

import hashlib
import hmac
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.safe_http import UnsafeURLError

SCHEMA_VERSION = "2026-01"

_IP_LITERAL_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


@dataclass
class DeliveryResult:
    ok: bool
    status_code: int | None = None
    latency_ms: int = 0
    error_code: str = ""
    error_message: str = ""
    response_preview: str = ""


def _scrub_internal_ips(text: str, target_url: str) -> str:
    """Ensure tenant-facing error messages never leak internal IPs not present in target_url."""
    if not text:
        return ""
    entered_host = (urlsplit(target_url).hostname or "").lower()

    def _replace(match: re.Match) -> str:
        ip_str = match.group(0)
        if ip_str == entered_host:
            return ip_str
        try:
            addr = ipaddress.ip_address(ip_str)
            if not addr.is_global:
                return "[internal-ip]"
        except ValueError:
            pass
        return ip_str

    return _IP_LITERAL_RE.sub(_replace, text)


def classify_http_exception(exc: Exception, url: str) -> tuple[str, str, int | None]:
    """Return (error_code, user_friendly_message, status_code) without leaking internal IPs."""
    if isinstance(exc, UnsafeURLError):
        msg = str(exc)
        lower = msg.lower()
        if "localhost" in lower or "private" in lower or "metadata" in lower or "allow-listed" in lower or "https" in lower:
            return "blocked_host", f"blocked: {msg}", None
        return "unsafe_url", f"blocked: {msg}", None

    if isinstance(exc, httpx.TimeoutException):
        return "timeout", "timeout: destination did not respond in time", None

    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code if exc.response is not None else None
        is_n8n = "n8n" in url.lower() or "webhook" in url.lower()
        if code == 404:
            if "n8n" in url.lower() or is_n8n:
                return (
                    "http_404",
                    "HTTP 404 from n8n – is the workflow active / using the Production URL?",
                    404,
                )
            return "http_404", "HTTP 404: endpoint not found", 404
        if code in (401, 403):
            return f"http_{code}", f"HTTP {code}: authentication or access denied by destination", code
        return f"http_{code or 'error'}", f"HTTP {code or 'error'} from destination", code

    if isinstance(exc, httpx.ConnectError):
        raw = str(exc)
        cause = exc.__cause__
        if isinstance(cause, ConnectionRefusedError) or "connection refused" in raw.lower():
            return "connection_refused", "connection refused by destination", None
        if isinstance(cause, socket.gaierror) or "name or service not known" in raw.lower() or "nodename" in raw.lower():
            return "dns_error", "DNS resolution failed for destination host", None
        if "ssl" in raw.lower() or "tls" in raw.lower() or "certificate" in raw.lower():
            return "tls_error", "TLS/SSL handshake failed with destination", None
        return "connection_error", _scrub_internal_ips(f"connection failed: {raw[:200]}", url), None

    if isinstance(exc, httpx.HTTPError):
        return "http_error", _scrub_internal_ips(str(exc)[:240], url), None

    return "delivery_error", _scrub_internal_ips(str(exc)[:240], url), None


def build_webhook_envelope(
    *,
    event: str,
    chatbot_id: str,
    chatbot_name: str,
    data: dict[str, Any],
    event_id: str,
    idempotency_key: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a versioned webhook envelope while preserving top-level compatibility fields."""
    envelope: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id,
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "idempotency_key": idempotency_key,
        "chatbot": {"id": chatbot_id, "name": chatbot_name},
        "data": data,
    }
    if extra:
        envelope.update(extra)
    return envelope


def sign_webhook_body(secret: str, raw_body: bytes) -> str:
    """Return GitHub/standard style `sha256=<hex>` HMAC-SHA256 signature."""
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _split_name(full_name: str) -> tuple[str, str]:
    parts = (full_name or "").strip().split(None, 1)
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def map_crm_payload(crm_type: str, envelope: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Map an event envelope to the configured CRM provider API shape and extra headers.

    For non-lead events or `Other`, returns the standard generic envelope untouched.
    """
    event = envelope.get("event")
    lead = envelope.get("lead") or (envelope.get("data") or {}).get("lead")
    if crm_type in ("", "Other", None) or event not in ("lead.created", "integration.test") or not isinstance(lead, dict):
        return envelope, {}

    first_name, last_name = _split_name(lead.get("name", ""))
    email = lead.get("email", "")
    phone = lead.get("phone", "")
    note = lead.get("note", "")

    if crm_type == "HubSpot":
        properties = {k: v for k, v in {
            "email": email,
            "firstname": first_name,
            "lastname": last_name,
            "phone": phone,
            "hs_lead_status": "NEW",
            "message": note,
        }.items() if v}
        return {"properties": properties}, {}

    if crm_type == "Salesforce":
        record = {k: v for k, v in {
            "FirstName": first_name,
            "LastName": last_name or first_name or "Website Lead",
            "Email": email,
            "Phone": phone,
            "Description": note,
            "Company": (lead.get("data") or {}).get("company") or "Website Visitor",
            "LeadSource": "Global Chatbot",
        }.items() if v}
        return record, {}

    if crm_type == "Zoho CRM":
        record = {k: v for k, v in {
            "First_Name": first_name,
            "Last_Name": last_name or first_name or "Website Lead",
            "Email": email,
            "Phone": phone,
            "Description": note,
            "Lead_Source": "Global Chatbot",
        }.items() if v}
        return {"data": [record]}, {}

    if crm_type == "Pipedrive":
        record: dict[str, Any] = {"name": lead.get("name") or email or "Website Lead"}
        if email:
            record["email"] = [{"value": email, "primary": True}]
        if phone:
            record["phone"] = [{"value": phone, "primary": True}]
        return record, {}

    return envelope, {}


def serialize_json_body(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
