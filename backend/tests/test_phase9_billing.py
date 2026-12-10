"""Phase 1 billing tests: feature flag, Stripe webhook signatures, idempotency, plan limits, and downgrade."""

import hashlib
import hmac
import json
import time

from app.core.config import settings
from app.core.database import SessionLocal
from app.models import Tenant
from app.services.billing import apply_plan_to_tenant, stripe_gateway
from tests.conftest import register


def _sign_stripe(payload: bytes, secret: str, ts: int | None = None) -> str:
    t = ts or int(time.time())
    signed = f"{t}.".encode("utf-8") + payload
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={t},v1={sig}"


def test_billing_flag_off_hides_endpoints_and_preserves_behavior(client):
    headers = register(client, email="bill_off@example.com")
    st = client.get("/api/billing/status", headers=headers)
    assert st.status_code == 200
    assert st.json()["billing_enabled"] is False

    assert client.post("/api/billing/checkout", headers=headers, json={"plan": "pro"}).status_code == 404
    assert client.post("/api/billing/portal", headers=headers).status_code == 404
    assert client.post("/api/billing/webhook", json={"id": "evt_1"}).status_code == 404


def test_billing_checkout_portal_and_webhook_idempotency_and_downgrade(client, monkeypatch):
    monkeypatch.setattr(settings, "billing_enabled", True)
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_test_123")
    monkeypatch.setattr(settings, "stripe_price_pro", "price_pro_test")
    monkeypatch.setattr(settings, "stripe_price_business", "price_biz_test")

    headers = register(client, email="bill_on@example.com")
    with SessionLocal() as db:
        tenant = db.query(Tenant).first()
        tenant_id = tenant.id
        apply_plan_to_tenant(db, tenant, "free", subscription_status="inactive")

    monkeypatch.setattr(stripe_gateway, "create_checkout_session", lambda **kw: "https://checkout.stripe.com/test_sess")
    monkeypatch.setattr(stripe_gateway, "create_portal_session", lambda **kw: "https://billing.stripe.com/test_portal")

    chk = client.post("/api/billing/checkout", headers=headers, json={"plan": "pro"})
    assert chk.status_code == 200 and chk.json()["url"].startswith("https://checkout.stripe.com")

    # Invalid signature must be rejected
    bad_wh = client.post(
        "/api/billing/webhook",
        content=b'{"id":"evt_bad","type":"checkout.session.completed"}',
        headers={"Stripe-Signature": "t=123,v1=deadbeef"},
    )
    assert bad_wh.status_code == 400

    # Valid checkout.session.completed upgrades tenant to pro
    ev_checkout = json.dumps(
        {
            "id": "evt_checkout_1",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "id": "cs_1",
                    "customer": "cus_123",
                    "subscription": "sub_123",
                    "client_reference_id": tenant_id,
                    "metadata": {"tenant_id": tenant_id, "plan": "pro"},
                }
            },
        }
    ).encode("utf-8")
    res1 = client.post(
        "/api/billing/webhook",
        content=ev_checkout,
        headers={"Stripe-Signature": _sign_stripe(ev_checkout, "whsec_test_123")},
    )
    assert res1.status_code == 200 and res1.json()["duplicate"] is False

    # Replay same event -> idempotent duplicate=True
    res2 = client.post(
        "/api/billing/webhook",
        content=ev_checkout,
        headers={"Stripe-Signature": _sign_stripe(ev_checkout, "whsec_test_123")},
    )
    assert res2.status_code == 200 and res2.json()["duplicate"] is True

    st = client.get("/api/billing/status", headers=headers).json()
    assert st["plan"] == "pro" and st["subscription_status"] == "active"

    # Portal works once customer is linked
    portal = client.post("/api/billing/portal", headers=headers)
    assert portal.status_code == 200 and "billing.stripe.com" in portal.json()["url"]

    # Subscription deleted -> downgrades to free without deleting bots/data
    bot = client.post("/api/chatbots", headers=headers, json={"name": "Preserved Bot"})
    assert bot.status_code == 201
    ev_del = json.dumps(
        {
            "id": "evt_del_1",
            "type": "customer.subscription.deleted",
            "data": {"object": {"id": "sub_123", "customer": "cus_123"}},
        }
    ).encode("utf-8")
    del_res = client.post(
        "/api/billing/webhook",
        content=ev_del,
        headers={"Stripe-Signature": _sign_stripe(ev_del, "whsec_test_123")},
    )
    assert del_res.status_code == 200
    st_after = client.get("/api/billing/status", headers=headers).json()
    assert st_after["plan"] == "free" and st_after["subscription_status"] == "canceled"
    assert st_after["usage"]["bots"] == 1  # Data preserved


def test_billing_plan_limits_enforced_when_enabled(client, monkeypatch):
    monkeypatch.setattr(settings, "billing_enabled", True)
    headers = register(client, email="limits@example.com")
    with SessionLocal() as db:
        tenant = db.query(Tenant).first()
        apply_plan_to_tenant(db, tenant, "free", subscription_status="inactive")

    # Free plan allows 1 bot and 1 seat
    assert client.post("/api/chatbots", headers=headers, json={"name": "Bot 1"}).status_code == 201
    bot2 = client.post("/api/chatbots", headers=headers, json={"name": "Bot 2"})
    assert bot2.status_code == 402

    invite = client.post("/api/team/invites", headers=headers, json={"email": "teammate@example.com", "role": "member"})
    assert invite.status_code == 402
