"""Catalogue of integration types a chatbot can connect to.

Each entry describes its config fields so the admin UI can render the form automatically.
To add a new integration: add an entry here, implement it in its own sub-package, and (if the
bot should be able to call it) expose a Tool in app.ai.tools.
"""

from typing import Any

from app.core.crypto import decrypt_secret, encrypt_secret

WEBHOOK_EVENTS: list[dict[str, str]] = [
    {"value": "conversation.started", "label": "Conversation started"},
    {"value": "lead.created", "label": "Lead created"},
    {"value": "handoff.requested", "label": "Human handoff requested"},
    {"value": "booking.offered", "label": "Booking link offered"},
    {"value": "conversation.ended", "label": "Conversation ended (idle timeout)"},
    {"value": "message.created", "label": "Message created"},
]

DEFAULT_WEBHOOK_EVENTS = ["lead.created"]

INTEGRATION_TYPES: dict[str, dict] = {
    "email": {
        "label": "Email notifications",
        "description": "Email the team when a lead is captured or the bot hands a conversation over.",
        "fields": [
            {"key": "to", "label": "Send to (comma separated)", "type": "text", "required": True},
            {"key": "notify_on_lead", "label": "Email on every new lead", "type": "boolean", "default": True},
            {"key": "smtp_host", "label": "SMTP host (blank = server default)", "type": "text"},
            {"key": "smtp_port", "label": "SMTP port", "type": "number"},
            {
                "key": "smtp_mode",
                "label": "SMTP security mode",
                "type": "select",
                "options": ["default", "starttls", "ssl", "none"],
                "default": "default",
            },
            {"key": "smtp_user", "label": "SMTP user", "type": "text"},
            {"key": "smtp_password", "label": "SMTP password", "type": "password", "secret": True},
            {"key": "from_email", "label": "From address", "type": "text"},
        ],
    },
    "crm_webhook": {
        "label": "CRM / Webhook",
        "description": "POST events and captured leads to a CRM API, Zapier, Make or n8n webhook.",
        "fields": [
            {
                "key": "crm_type",
                "label": "CRM provider",
                "type": "select",
                "options": ["HubSpot", "Salesforce", "Zoho CRM", "Pipedrive", "Other"],
                "default": "Other",
            },
            {"key": "url", "label": "Webhook / API URL", "type": "text", "required": True},
            {
                "key": "auth_token",
                "label": "Bearer token / API key (optional)",
                "type": "password",
                "secret": True,
            },
            {
                "key": "secret",
                "label": "Signing secret (X-Webhook-Signature & X-Webhook-Secret)",
                "type": "password",
                "secret": True,
            },
            {
                "key": "events",
                "label": "Events",
                "type": "multiselect",
                "options": [e["value"] for e in WEBHOOK_EVENTS],
                "option_labels": {e["value"]: e["label"] for e in WEBHOOK_EVENTS},
                "default": DEFAULT_WEBHOOK_EVENTS,
            },
        ],
    },
    "booking": {
        "label": "Appointment booking",
        "description": "Share a booking link or connect Cal.com API v2 to list slots and book appointments.",
        "fields": [
            {
                "key": "provider",
                "label": "Booking provider",
                "type": "select",
                "options": ["link", "calcom"],
                "default": "link",
            },
            {"key": "booking_url", "label": "Booking page URL (used in link mode or fallback)", "type": "text"},
            {"key": "calcom_api_key", "label": "Cal.com API key (v2)", "type": "password", "secret": True},
            {"key": "calcom_event_type_id", "label": "Cal.com Event Type ID", "type": "text"},
            {"key": "instructions", "label": "Extra instructions for the visitor", "type": "text"},
        ],
    },
    "custom_api": {
        "label": "Custom API tool",
        "description": "Expose any HTTP endpoint to the bot as a tool (order status, stock lookup, …).",
        "fields": [
            {"key": "tool_name", "label": "Tool name (snake_case)", "type": "text", "required": True},
            {"key": "description", "label": "When should the bot use it?", "type": "textarea", "required": True},
            {"key": "url", "label": "Endpoint URL", "type": "text", "required": True},
            {"key": "method", "label": "HTTP method", "type": "select", "options": ["GET", "POST"], "default": "GET"},
            {"key": "headers", "label": "Headers (JSON)", "type": "json", "secret": True},
            {
                "key": "parameters",
                "label": "Parameters (JSON schema)",
                "type": "json",
                "default": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            },
        ],
    },
}

SECRET_MASK = "••••••••"


def secret_keys(integration_type: str) -> set[str]:
    spec = INTEGRATION_TYPES.get(integration_type, {})
    return {f["key"] for f in spec.get("fields", []) if f.get("secret")}


def mask_config(integration_type: str, config: dict) -> dict:
    return {k: (SECRET_MASK if k in secret_keys(integration_type) and v else v) for k, v in (config or {}).items()}


def encrypt_integration_config(integration_type: str, config: dict[str, Any]) -> dict[str, Any]:
    """Encrypt secret fields in an integration config dictionary before persisting to DB."""
    encrypted = dict(config or {})
    for key in secret_keys(integration_type):
        val = encrypted.get(key)
        if val not in (None, "", {}, SECRET_MASK):
            encrypted[key] = encrypt_secret(val)
    return encrypted


def decrypt_integration_config(integration_type: str, config: dict[str, Any]) -> dict[str, Any]:
    """Decrypt secret fields in an integration config dictionary for runtime delivery."""
    decrypted = dict(config or {})
    spec_fields = {f["key"]: f for f in INTEGRATION_TYPES.get(integration_type, {}).get("fields", [])}
    for key in secret_keys(integration_type):
        val = decrypted.get(key)
        if val not in (None, "", {}):
            is_json = spec_fields.get(key, {}).get("type") == "json"
            decrypted[key] = decrypt_secret(val, parse_json=is_json)
    return decrypted


def merge_config(integration_type: str, old: dict, new: dict) -> dict:
    """Keep stored secrets when the admin UI sends back the mask unchanged."""
    merged = dict(new)
    for key in secret_keys(integration_type):
        if merged.get(key) == SECRET_MASK:
            merged[key] = old.get(key, "")
    return merged


def subscribed_events(config: dict | None) -> list[str]:
    """Return the configured webhook event list, preserving legacy default ['lead.created']."""
    if not config or "events" not in config or config["events"] is None:
        return list(DEFAULT_WEBHOOK_EVENTS)
    events = config["events"]
    if isinstance(events, list):
        return [str(e) for e in events if e]
    return list(DEFAULT_WEBHOOK_EVENTS)
