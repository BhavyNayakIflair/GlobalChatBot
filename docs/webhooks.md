# Webhooks & CRM Integrations

Global Chatbot sends outbound webhook events from the background worker (`python -m app.worker`) when subscribed events occur.

## Supported Events

Configure which events an integration receives in **Integrations → CRM / Webhook → Events** (defaults to `lead.created`):

| Event | Trigger |
|---|---|
| `conversation.started` | A new visitor conversation is opened |
| `lead.created` | `capture_lead` tool saves a visitor lead |
| `handoff.requested` | `handoff_to_human` tool escalates to a human |
| `booking.offered` | `book_appointment` tool provides a booking link |
| `conversation.ended` | Open conversation reaches `CONVERSATION_IDLE_TIMEOUT_MINUTES` without activity |
| `message.created` | Every user or assistant message (off by default) |
| `integration.test` | Triggered manually via **Send test** in the admin UI |

## Envelope Schema (`schema_version: "2026-01"`)

```json
{
  "schema_version": "2026-01",
  "event_id": "evt_7f4b2c1a9e034b12",
  "event": "lead.created",
  "timestamp": "2026-12-04T07:30:00+00:00",
  "idempotency_key": "lead.created:1f2e3d...",
  "chatbot": {
    "id": "bot-uuid",
    "name": "Acme Assistant"
  },
  "data": {
    "lead": {
      "id": "lead-uuid",
      "name": "Alice",
      "email": "alice@example.com",
      "phone": "+1-555-0100",
      "note": "Interested in Pro plan",
      "conversation_id": "conv-uuid",
      "data": { "page_url": "https://acme.example/pricing" },
      "created_at": "2026-12-04T07:30:00+00:00"
    }
  },
  "lead": { "...same lead object for backward compatibility..." }
}
```

## Security Headers & HMAC Verification

Every webhook request includes:
- `Content-Type: application/json`
- `X-Webhook-Event: <event>`
- `X-Webhook-Id: <event_id>`
- `X-Idempotency-Key: <idempotency_key>`

When a **Signing secret** is configured:
- `X-Webhook-Signature: sha256=<hex>` — HMAC-SHA256 of the raw UTF-8 JSON request body
- `X-Webhook-Secret: <secret>` — legacy shared-secret header kept for backwards compatibility

Python verification example:

```python
import hmac, hashlib

def verify_signature(raw_body: bytes, secret: str, header_sig: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header_sig)
```

## CRM Provider Presets

When **CRM provider** is set to one of the presets below, `lead.created` (and `integration.test`) payloads are automatically mapped to that provider's create-contact shape, and **Bearer token / API key** is attached as the provider's auth header:

- **HubSpot**: `{ "properties": { "email", "firstname", "lastname", "phone", "hs_lead_status": "NEW", "message" } }` with `Authorization: Bearer <token>`
- **Salesforce**: `{ "FirstName", "LastName", "Email", "Phone", "Description", "Company", "LeadSource": "Global Chatbot" }` with `Authorization: Bearer <token>`
- **Zoho CRM**: `{ "data": [{ "First_Name", "Last_Name", "Email", "Phone", "Description", "Lead_Source": "Global Chatbot" }] }` with `Authorization: Zoho-oauthtoken <token>`
- **Pipedrive**: `{ "name", "email": [{ "value", "primary": true }], "phone": [{ "value", "primary": true }] }` with `x-api-token: <token>`
- **Other**: sends the standard envelope JSON above (ideal for n8n, Make, Zapier, and custom webhooks).

## n8n Example (Self-Hosted & n8n Cloud)

### 1. Self-hosted n8n (Docker / localhost / LAN)
By default, outbound HTTP requests only allow public HTTPS on port 443. To allow your self-hosted n8n instance, add it to `OUTBOUND_ALLOWED_HOSTS` in `backend/.env`:

```dotenv
# Docker Compose service name or localhost
OUTBOUND_ALLOWED_HOSTS=localhost:5678,n8n:5678
```

Cloud metadata ranges (`169.254.0.0/16`, `fe80::/10`, `metadata.google.internal`) remain **always blocked**.

### 2. n8n Workflow Setup
1. Add a **Webhook** trigger node in n8n:
   - **HTTP Method**: `POST`
   - **Path**: e.g. `global-chatbot`
   - **Authentication**: Header Auth (`X-Webhook-Secret`) or verify `X-Webhook-Signature` in a **Code** node.
2. **Activate** the workflow and copy the **Production URL** (e.g. `http://n8n:5678/webhook/global-chatbot` or `https://your-instance.app.n8n.cloud/webhook/global-chatbot`).
   - Using an inactive workflow or a Test URL without listening returns `HTTP 404 from n8n – is the workflow active / using the Production URL?`.
3. In Global Chatbot **Chatbots → Integrations → Add CRM / Webhook**:
   - **CRM provider**: `Other`
   - **Webhook / API URL**: paste your n8n Production URL
   - **Events**: check `lead.created`, `handoff.requested`, etc.
   - Click **Save**, then click **Send test** to verify `HTTP 200` and latency.

In downstream n8n nodes, access fields via `{{$json.body.event}}`, `{{$json.body.data.lead.email}}`, or `{{$json.body.chatbot.name}}`.
