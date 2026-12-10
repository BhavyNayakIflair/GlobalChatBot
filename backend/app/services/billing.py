"""Feature-flagged Stripe billing, plan limits, usage snapshots, and idempotent webhook processing."""

import hashlib
import hmac
import logging
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import BillingEvent, Chatbot, KnowledgeDocument, TeamInvite, Tenant, UsageLog, User
from app.services.audit import record_audit_event

logger = logging.getLogger(__name__)

PLAN_LIMITS: dict[str, dict[str, int]] = {
    "free": {
        "messages_per_month": 500,
        "bots": 1,
        "knowledge_mb": 5,
        "seats": 1,
        "monthly_token_quota": 200_000,
        "daily_message_quota": 100,
    },
    "pro": {
        "messages_per_month": 10_000,
        "bots": 5,
        "knowledge_mb": 100,
        "seats": 5,
        "monthly_token_quota": 1_000_000,
        "daily_message_quota": 1_000,
    },
    "business": {
        "messages_per_month": 100_000,
        "bots": 25,
        "knowledge_mb": 1000,
        "seats": 25,
        "monthly_token_quota": 10_000_000,
        "daily_message_quota": 10_000,
    },
}


def normalize_plan_name(plan: str | None) -> str:
    raw = (plan or "free").strip().lower()
    if raw == "enterprise":
        return "business"
    return raw if raw in PLAN_LIMITS else "free"


def get_plan_limits(plan: str | None) -> dict[str, int]:
    return dict(PLAN_LIMITS[normalize_plan_name(plan)])


def apply_plan_to_tenant(
    db: Session,
    tenant: Tenant,
    plan: str,
    *,
    subscription_status: str | None = None,
) -> Tenant:
    """Update tenant plan and synchronized quota fields without deleting any tenant data."""
    normalized = normalize_plan_name(plan)
    limits = PLAN_LIMITS[normalized]
    tenant.plan = normalized
    tenant.monthly_token_quota = limits["monthly_token_quota"]
    tenant.daily_message_quota = limits["daily_message_quota"]
    if subscription_status is not None:
        tenant.subscription_status = subscription_status
    db.commit()
    db.refresh(tenant)
    return tenant


def get_tenant_usage_snapshot(db: Session, tenant_id: str) -> dict[str, Any]:
    """Compute current month messages, bot count, knowledge MB, and active/pending seats."""
    now = datetime.now(timezone.utc)
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    messages_this_month = (
        db.scalar(
            select(func.count(UsageLog.id)).where(
                UsageLog.tenant_id == tenant_id,
                UsageLog.created_at >= start_of_month,
            )
        )
        or 0
    )
    bots = (
        db.scalar(select(func.count(Chatbot.id)).where(Chatbot.tenant_id == tenant_id))
        or 0
    )
    knowledge_chars = (
        db.scalar(
            select(func.coalesce(func.sum(func.length(KnowledgeDocument.content)), 0))
            .join(Chatbot, KnowledgeDocument.chatbot_id == Chatbot.id)
            .where(Chatbot.tenant_id == tenant_id)
        )
        or 0
    )
    active_users = (
        db.scalar(
            select(func.count(User.id)).where(
                User.tenant_id == tenant_id,
                User.is_active.is_(True),
            )
        )
        or 0
    )
    pending_invites = (
        db.scalar(
            select(func.count(TeamInvite.id)).where(
                TeamInvite.tenant_id == tenant_id,
                TeamInvite.accepted_at.is_(None),
                TeamInvite.expires_at > now,
            )
        )
        or 0
    )
    return {
        "messages_this_month": int(messages_this_month),
        "bots": int(bots),
        "knowledge_bytes": int(knowledge_chars),
        "knowledge_mb": round(int(knowledge_chars) / (1024 * 1024), 2),
        "seats": int(active_users + pending_invites),
    }


def enforce_bot_limit(db: Session, tenant: Tenant) -> None:
    if not settings.billing_enabled:
        return
    limits = get_plan_limits(tenant.plan)
    usage = get_tenant_usage_snapshot(db, tenant.id)
    if usage["bots"] >= limits["bots"]:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"Your '{normalize_plan_name(tenant.plan)}' plan allows up to {limits['bots']} chatbot(s). Upgrade to add more.",
        )


def enforce_seat_limit(db: Session, tenant: Tenant) -> None:
    if not settings.billing_enabled:
        return
    limits = get_plan_limits(tenant.plan)
    usage = get_tenant_usage_snapshot(db, tenant.id)
    if usage["seats"] >= limits["seats"]:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"Your '{normalize_plan_name(tenant.plan)}' plan allows up to {limits['seats']} team seat(s). Upgrade to invite more.",
        )


def enforce_knowledge_limit(db: Session, tenant: Tenant, added_bytes: int) -> None:
    if not settings.billing_enabled:
        return
    limits = get_plan_limits(tenant.plan)
    usage = get_tenant_usage_snapshot(db, tenant.id)
    max_bytes = limits["knowledge_mb"] * 1024 * 1024
    if usage["knowledge_bytes"] + max(0, added_bytes) > max_bytes:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"Your '{normalize_plan_name(tenant.plan)}' plan allows up to {limits['knowledge_mb']} MB of knowledge. Upgrade for more storage.",
        )


def verify_stripe_signature(payload: bytes, sig_header: str, secret: str, *, tolerance: int = 300) -> bool:
    """Verify Stripe's `t=...,v1=...` webhook signature using constant-time HMAC-SHA256."""
    if not sig_header or not secret:
        return False
    parts: dict[str, list[str]] = {}
    for item in sig_header.split(","):
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        parts.setdefault(k.strip(), []).append(v.strip())

    timestamps = parts.get("t") or []
    signatures = parts.get("v1") or []
    if not timestamps or not signatures:
        return False
    try:
        ts = int(timestamps[0])
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > tolerance:
        return False

    signed_payload = f"{ts}.".encode("utf-8") + payload
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


class StripeGateway:
    """Minimal Stripe REST API client (test-mode safe, cleanly mockable in unit tests)."""

    BASE_URL = "https://api.stripe.com/v1"

    def _headers(self) -> dict[str, str]:
        if not settings.stripe_secret_key:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Stripe secret key is not configured")
        return {"Authorization": f"Bearer {settings.stripe_secret_key}"}

    def create_checkout_session(self, *, tenant: Tenant, plan: str, user_email: str) -> str:
        price_map = {
            "pro": settings.stripe_price_pro,
            "business": settings.stripe_price_business,
        }
        price_id = price_map.get(plan)
        if not price_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Stripe price for '{plan}' is not configured")

        data: dict[str, str] = {
            "mode": "subscription",
            "line_items[0][price]": price_id,
            "line_items[0][quantity]": "1",
            "success_url": f"{settings.frontend_url.rstrip('/')}/settings?billing=success",
            "cancel_url": f"{settings.frontend_url.rstrip('/')}/settings?billing=canceled",
            "client_reference_id": tenant.id,
            "metadata[tenant_id]": tenant.id,
            "metadata[plan]": plan,
            "subscription_data[metadata][tenant_id]": tenant.id,
            "subscription_data[metadata][plan]": plan,
        }
        if tenant.stripe_customer_id:
            data["customer"] = tenant.stripe_customer_id
        else:
            data["customer_email"] = user_email

        with httpx.Client(timeout=15.0) as client:
            resp = client.post(f"{self.BASE_URL}/checkout/sessions", headers=self._headers(), data=data)
            if resp.status_code >= 400:
                logger.warning("Stripe checkout error (%s): %s", resp.status_code, resp.text[:200])
                raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Failed to create Stripe checkout session")
            return resp.json()["url"]

    def create_portal_session(self, *, tenant: Tenant) -> str:
        if not tenant.stripe_customer_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "No active Stripe customer for this workspace")
        data = {
            "customer": tenant.stripe_customer_id,
            "return_url": f"{settings.frontend_url.rstrip('/')}/settings",
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(f"{self.BASE_URL}/billing_portal/sessions", headers=self._headers(), data=data)
            if resp.status_code >= 400:
                logger.warning("Stripe portal error (%s): %s", resp.status_code, resp.text[:200])
                raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Failed to create Stripe portal session")
            return resp.json()["url"]


stripe_gateway = StripeGateway()


def _plan_from_price_id(price_id: str | None) -> str | None:
    if not price_id:
        return None
    if settings.stripe_price_business and price_id == settings.stripe_price_business:
        return "business"
    if settings.stripe_price_pro and price_id == settings.stripe_price_pro:
        return "pro"
    return None


def _resolve_tenant_for_event(db: Session, obj: dict[str, Any]) -> Tenant | None:
    meta = obj.get("metadata") or {}
    tenant_id = obj.get("client_reference_id") or meta.get("tenant_id")
    if tenant_id:
        t = db.get(Tenant, str(tenant_id))
        if t:
            return t
    customer_id = obj.get("customer")
    if customer_id:
        t = db.scalar(select(Tenant).where(Tenant.stripe_customer_id == str(customer_id)))
        if t:
            return t
    subscription_id = obj.get("subscription") or obj.get("id")
    if subscription_id:
        return db.scalar(select(Tenant).where(Tenant.stripe_subscription_id == str(subscription_id)))
    return None


def handle_stripe_event(db: Session, event: dict[str, Any]) -> dict[str, Any]:
    """Process a verified Stripe webhook event idempotently."""
    event_id = str(event.get("id") or "")
    event_type = str(event.get("type") or "")
    if not event_id or not event_type:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Stripe event payload")

    existing = db.scalar(select(BillingEvent).where(BillingEvent.stripe_event_id == event_id))
    if existing:
        return {"received": True, "duplicate": True, "event_id": event_id}

    obj = (event.get("data") or {}).get("object") or {}
    tenant = _resolve_tenant_for_event(db, obj)

    if tenant:
        if event_type == "checkout.session.completed":
            if obj.get("customer"):
                tenant.stripe_customer_id = str(obj["customer"])
            if obj.get("subscription"):
                tenant.stripe_subscription_id = str(obj["subscription"])
            target_plan = normalize_plan_name((obj.get("metadata") or {}).get("plan") or "pro")
            apply_plan_to_tenant(db, tenant, target_plan, subscription_status="active")

        elif event_type == "customer.subscription.updated":
            sub_status = str(obj.get("status") or "active")
            if obj.get("customer"):
                tenant.stripe_customer_id = str(obj["customer"])
            if obj.get("id"):
                tenant.stripe_subscription_id = str(obj["id"])
            items = ((obj.get("items") or {}).get("data")) or []
            price_id = ((items[0].get("price") or {}).get("id")) if items else None
            mapped_plan = _plan_from_price_id(price_id) or (obj.get("metadata") or {}).get("plan")
            if sub_status in ("canceled", "unpaid", "incomplete_expired"):
                apply_plan_to_tenant(db, tenant, "free", subscription_status=sub_status)
            elif mapped_plan:
                apply_plan_to_tenant(db, tenant, mapped_plan, subscription_status=sub_status)
            else:
                tenant.subscription_status = sub_status
                db.commit()

        elif event_type == "customer.subscription.deleted":
            tenant.stripe_subscription_id = None
            apply_plan_to_tenant(db, tenant, "free", subscription_status="canceled")

        elif event_type == "invoice.payment_failed":
            attempt = int(obj.get("attempt_count") or 1)
            next_attempt = obj.get("next_payment_attempt")
            if next_attempt is None or attempt >= 3:
                apply_plan_to_tenant(db, tenant, "free", subscription_status="past_due")
            else:
                tenant.subscription_status = "past_due"
                db.commit()

        record_audit_event(
            db,
            tenant_id=tenant.id,
            actor=None,
            action=f"billing.{event_type}",
            target_type="tenant",
            target_id=tenant.id,
            meta={"stripe_event_id": event_id, "plan": tenant.plan, "subscription_status": tenant.subscription_status},
        )

    ledger = BillingEvent(
        stripe_event_id=event_id,
        event_type=event_type,
        tenant_id=tenant.id if tenant else None,
        payload={"type": event_type, "object_id": obj.get("id")},
    )
    db.add(ledger)
    db.commit()
    return {"received": True, "duplicate": False, "event_id": event_id}
