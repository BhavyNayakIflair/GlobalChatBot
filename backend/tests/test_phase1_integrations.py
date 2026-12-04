import hashlib
import hmac
import json
import smtplib
from types import SimpleNamespace

import httpx
import pytest

from app.core import crypto, jobs, safe_http
from app.core.config import settings
from app.core.database import SessionLocal
from app.integrations import crm, decrypt_integration_config, email as email_integration, encrypt_integration_config
from app.models import Conversation, Integration, IntegrationCall, Job
from app.worker import sweep_idle_conversations


def test_outbound_policy_allows_explicit_host_and_blocks_metadata(monkeypatch):
    monkeypatch.setattr(settings, "outbound_allowed_hosts", "localhost:5678,n8n:5678,192.168.1.0/24")
    monkeypatch.setattr(settings, "outbound_allow_http", False)

    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda host, port, **_kw: [(2, 1, 6, "", ("127.0.0.1" if host == "localhost" else "172.18.0.5", port))],
    )

    assert str(safe_http.validate_outbound_url("http://localhost:5678/webhook/test")) == "http://localhost:5678/webhook/test"
    assert str(safe_http.validate_outbound_url("http://n8n:5678/webhook/prod")) == "http://n8n:5678/webhook/prod"

    # Unlisted host + http or custom port is still blocked
    with pytest.raises(safe_http.UnsafeURLError):
        safe_http.validate_outbound_url("http://evil.example/hook")
    with pytest.raises(safe_http.UnsafeURLError):
        safe_http.validate_outbound_url("http://localhost:9999/other")

    # LAN CIDR rule works for matching IP
    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda host, port, **_kw: [(2, 1, 6, "", ("192.168.1.50", port))],
    )
    assert str(safe_http.validate_outbound_url("http://192.168.1.50:5678/hook")) == "http://192.168.1.50:5678/hook"

    # Cloud metadata is ALWAYS blocked, even if allow-list contains 169.254.0.0/16
    monkeypatch.setattr(settings, "outbound_allowed_hosts", "169.254.0.0/16,metadata.google.internal")
    monkeypatch.setattr(
        safe_http.socket,
        "getaddrinfo",
        lambda host, port, **_kw: [(2, 1, 6, "", ("169.254.169.254", port))],
    )
    with pytest.raises(safe_http.UnsafeURLError, match="metadata"):
        safe_http.validate_outbound_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(safe_http.UnsafeURLError, match="metadata"):
        safe_http.validate_outbound_url("http://metadata.google.internal/computeMetadata/v1/")


def test_integration_secrets_encrypted_at_rest_and_rotated(monkeypatch):
    from cryptography.fernet import Fernet

    key1 = Fernet.generate_key().decode()
    key2 = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "integration_encryption_key", key1)

    plain = {"url": "https://hooks.example/crm", "secret": "super-secret", "auth_token": "tok-123"}
    encrypted = encrypt_integration_config("crm_webhook", plain)
    assert encrypted["secret"].startswith("enc:v1:")
    assert encrypted["auth_token"].startswith("enc:v1:")
    assert encrypted["url"] == "https://hooks.example/crm"

    decrypted = decrypt_integration_config("crm_webhook", encrypted)
    assert decrypted == plain

    # Key rotation: key2 becomes primary, key1 stays in list for decryption
    monkeypatch.setattr(settings, "integration_encryption_key", f"{key2},{key1}")
    assert decrypt_integration_config("crm_webhook", encrypted)["secret"] == "super-secret"
    rotated = crypto.rotate_secret(encrypted["secret"])
    assert rotated != encrypted["secret"]
    # After dropping key1, rotated value still decrypts with key2 alone
    monkeypatch.setattr(settings, "integration_encryption_key", key2)
    assert crypto.decrypt_secret(rotated) == "super-secret"


def test_job_payload_does_not_contain_secrets_and_worker_decrypts(client, auth, chatbot, monkeypatch):
    delivered = []

    def fake_safe_request(method, url, **kwargs):
        delivered.append((method, url, kwargs))
        return httpx.Response(200, text="ok", request=httpx.Request(method, url))

    monkeypatch.setattr(crm, "safe_request", fake_safe_request)

    res = client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={
            "type": "crm_webhook",
            "config": {
                "crm_type": "Other",
                "url": "https://hooks.example/n8n",
                "secret": "my-secret",
                "auth_token": "bearer-xyz",
                "events": ["lead.created"],
            },
        },
        headers=auth,
    )
    assert res.status_code == 201
    integration_id = res.json()["id"]

    # Confirm secret is encrypted in DB
    with SessionLocal() as db:
        row = db.get(Integration, integration_id)
        assert row.config["secret"].startswith("enc:v1:")
        assert row.config["auth_token"].startswith("enc:v1:")

    # Trigger lead capture
    cfg = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()
    chat_res = client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "My email is bob@example.com, please contact me", "visitor_id": "v-bob"},
        headers={"X-Widget-Token": cfg["widget_token"]},
    )
    assert chat_res.status_code == 200

    with SessionLocal() as db:
        from sqlalchemy import select

        job = db.scalars(select(Job).where(Job.job_type == "crm_webhook")).first()
        assert job is not None
        assert "config" not in job.payload
        assert job.payload["integration_id"] == integration_id
        job_id = job.id

    assert jobs.process_job(job_id) is True
    assert len(delivered) == 1
    _method, url, kwargs = delivered[0]
    assert url == "https://hooks.example/n8n"
    headers = kwargs["headers"]
    raw_body = kwargs["content"]
    assert headers["X-Webhook-Secret"] == "my-secret"
    assert headers["Authorization"] == "Bearer bearer-xyz"
    expected_sig = "sha256=" + hmac.new(b"my-secret", raw_body, hashlib.sha256).hexdigest()
    assert headers["X-Webhook-Signature"] == expected_sig
    assert headers["X-Webhook-Event"] == "lead.created"


def test_crm_hubspot_preset_and_typed_errors(monkeypatch):
    captured = []

    def fake_ok(method, url, **kwargs):
        captured.append(json.loads(kwargs["content"].decode("utf-8")))
        return httpx.Response(201, text='{"id":"123"}', request=httpx.Request(method, url))

    monkeypatch.setattr(crm, "safe_request", fake_ok)
    res = crm.deliver_webhook(
        {"crm_type": "HubSpot", "url": "https://api.hubapi.com/crm/v3/objects/contacts", "auth_token": "pat-123"},
        {
            "event": "lead.created",
            "lead": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-0100", "note": "Demo"},
        },
    )
    assert res.ok is True
    assert res.status_code == 201
    assert captured[0] == {
        "properties": {
            "email": "jane@example.com",
            "firstname": "Jane",
            "lastname": "Doe",
            "phone": "555-0100",
            "hs_lead_status": "NEW",
            "message": "Demo",
        }
    }

    # Typed 404 n8n error
    def fake_404(method, url, **kwargs):
        req = httpx.Request(method, url)
        resp = httpx.Response(404, request=req)
        raise httpx.HTTPStatusError("Not Found", request=req, response=resp)

    monkeypatch.setattr(crm, "safe_request", fake_404)
    err_res = crm.deliver_webhook({"crm_type": "Other", "url": "https://n8n.example/webhook/abc"}, {"event": "integration.test"})
    assert err_res.ok is False
    assert err_res.status_code == 404
    assert "n8n" in err_res.error_message and "active" in err_res.error_message

    # Blocked host does not leak internal IP
    monkeypatch.setattr(
        crm,
        "safe_request",
        lambda *_a, **_kw: (_ for _ in ()).throw(safe_http.UnsafeURLError("Requests to private or reserved IP addresses are not allowed.")),
    )
    blocked_res = crm.deliver_webhook({"url": "https://internal.local/hook"}, {"event": "integration.test"})
    assert blocked_res.ok is False
    assert blocked_res.error_code == "blocked_host"
    assert blocked_res.error_message.startswith("blocked:")


def test_integration_test_endpoint_and_email_ssl_mode(client, auth, chatbot, monkeypatch):
    # Create webhook integration and test it
    created = client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={"type": "crm_webhook", "config": {"url": "http://localhost:5678/webhook/test"}},
        headers=auth,
    )
    assert created.status_code == 201
    int_id = created.json()["id"]

    # Without allow-list, test fails cleanly with typed blocked message
    test_res = client.post(f"/api/chatbots/{chatbot['id']}/integrations/{int_id}/test", headers=auth)
    assert test_res.status_code == 200
    body = test_res.json()
    assert body["ok"] is False
    assert body["error_code"] == "blocked_host"
    assert "blocked:" in body["error_message"]

    # Recorded in integration-calls
    calls = client.get("/api/integration-calls", params={"integration_id": int_id}, headers=auth).json()
    assert len(calls) == 1
    assert calls[0]["api_name"] == "integration.test"
    assert calls[0]["status"] == "failed"
    assert calls[0]["error_message"] == body["error_message"]

    # Email SSL mode (port 465)
    ssl_calls = []

    class FakeSMTPSSL:
        def __init__(self, host, port, timeout=15, context=None):
            ssl_calls.append((host, port))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def login(self, user, password):
            ssl_calls.append(("login", user))

        def send_message(self, msg):
            ssl_calls.append(("send", msg["Subject"]))

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)
    email_int = client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={
            "type": "email",
            "config": {
                "to": "ops@example.com",
                "smtp_host": "smtp.example.com",
                "smtp_port": 465,
                "smtp_mode": "ssl",
                "smtp_user": "mailer",
                "smtp_password": "pw",
            },
        },
        headers=auth,
    ).json()

    email_test = client.post(f"/api/chatbots/{chatbot['id']}/integrations/{email_int['id']}/test", headers=auth)
    assert email_test.status_code == 200
    assert email_test.json()["ok"] is True
    assert ("smtp.example.com", 465) in ssl_calls
    assert ("login", "mailer") in ssl_calls


def test_webhook_events_and_idle_conversation_ended(client, auth, chatbot):
    client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={
            "type": "crm_webhook",
            "config": {
                "url": "https://hooks.example/events",
                "events": ["conversation.started", "booking.offered", "conversation.ended"],
            },
        },
        headers=auth,
    )
    client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={"type": "booking", "config": {"booking_url": "https://calendly.com/acme/demo"}},
        headers=auth,
    )

    cfg = client.get(f"/api/public/chatbots/{chatbot['public_key']}/config").json()
    res = client.post(
        f"/api/public/chatbots/{chatbot['public_key']}/chat",
        json={"message": "Can I book a demo?", "visitor_id": "v-events"},
        headers={"X-Widget-Token": cfg["widget_token"]},
    )
    assert res.status_code == 200
    conv_id = res.json()["conversation_id"]

    # Backdate conversation updated_at to trigger idle timeout
    from datetime import datetime, timedelta, timezone

    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        conv.updated_at = datetime.now(timezone.utc) - timedelta(hours=2)
        db.commit()

    ended = sweep_idle_conversations()
    assert ended == 1
    # Running again is idempotent
    assert sweep_idle_conversations() == 0

    with SessionLocal() as db:
        from sqlalchemy import select

        events = [
            j.payload["event"]
            for j in db.scalars(select(Job).where(Job.job_type == "crm_webhook")).all()
        ]
    assert set(events) == {"conversation.started", "booking.offered", "conversation.ended"}
