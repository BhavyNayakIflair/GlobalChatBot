"""Catalogue of integration types a chatbot can connect to.

Each entry describes its config fields so the admin UI can render the form automatically.
To add a new integration: add an entry here, implement it in its own sub-package, and (if the
bot should be able to call it) expose a Tool in app.ai.tools.
"""

INTEGRATION_TYPES: dict[str, dict] = {
    "email": {
        "label": "Email notifications",
        "description": "Email the team when a lead is captured or the bot hands a conversation over.",
        "fields": [
            {"key": "to", "label": "Send to (comma separated)", "type": "text", "required": True},
            {"key": "notify_on_lead", "label": "Email on every new lead", "type": "boolean", "default": True},
            {"key": "smtp_host", "label": "SMTP host (blank = server default)", "type": "text"},
            {"key": "smtp_port", "label": "SMTP port", "type": "number"},
            {"key": "smtp_user", "label": "SMTP user", "type": "text"},
            {"key": "smtp_password", "label": "SMTP password", "type": "password", "secret": True},
            {"key": "from_email", "label": "From address", "type": "text"},
        ],
    },
    "crm_webhook": {
        "label": "CRM / Webhook",
        "description": "POST every captured lead as JSON to a CRM, Zapier, Make or n8n webhook.",
        "fields": [
            {
                "key": "crm_type", "label": "CRM provider", "type": "select",
                "options": ["HubSpot", "Salesforce", "Zoho CRM", "Pipedrive", "Other"],
                "default": "Other",
            },
            {"key": "url", "label": "Webhook URL", "type": "text", "required": True},
            {"key": "secret", "label": "Shared secret (sent as X-Webhook-Secret)", "type": "password", "secret": True},
        ],
    },
    "booking": {
        "label": "Appointment booking",
        "description": "Let the bot offer a booking link (Calendly, Cal.com, Google Calendar, …).",
        "fields": [
            {"key": "booking_url", "label": "Booking page URL", "type": "text", "required": True},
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
    return {k: (SECRET_MASK if k in secret_keys(integration_type) and v else v) for k, v in config.items()}


def merge_config(integration_type: str, old: dict, new: dict) -> dict:
    """Keep stored secrets when the admin UI sends back the mask unchanged."""
    merged = dict(new)
    for key in secret_keys(integration_type):
        if merged.get(key) == SECRET_MASK:
            merged[key] = old.get(key, "")
    return merged
