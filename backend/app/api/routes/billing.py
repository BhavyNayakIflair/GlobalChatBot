"""Stripe billing routes (feature-flagged behind BILLING_ENABLED)."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.api.deps import DB, require_role
from app.core.config import settings
from app.models import User
from app.services.billing import (
    PLAN_LIMITS,
    get_plan_limits,
    get_tenant_usage_snapshot,
    handle_stripe_event,
    normalize_plan_name,
    stripe_gateway,
    verify_stripe_signature,
)

router = APIRouter(prefix="/billing", tags=["billing"])


class CheckoutRequest(BaseModel):
    plan: str = Field(pattern="^(pro|business)$")


def _require_billing_enabled() -> None:
    if not settings.billing_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Billing is disabled")


@router.get("/status")
def billing_status(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
):
    """Return current plan, limits, and usage. Always returns `billing_enabled` so UI can hide Billing when off."""
    tenant = user.tenant
    plan = normalize_plan_name(tenant.plan)
    return {
        "billing_enabled": settings.billing_enabled,
        "plan": plan,
        "subscription_status": tenant.subscription_status,
        "limits": get_plan_limits(plan),
        "available_plans": {k: {"messages_per_month": v["messages_per_month"], "bots": v["bots"], "knowledge_mb": v["knowledge_mb"], "seats": v["seats"]} for k, v in PLAN_LIMITS.items()},
        "usage": get_tenant_usage_snapshot(db, tenant.id),
    }


@router.post("/checkout")
def create_checkout_session(
    body: CheckoutRequest,
    user: User = Depends(require_role("owner", "admin")),
):
    _require_billing_enabled()
    url = stripe_gateway.create_checkout_session(tenant=user.tenant, plan=body.plan, user_email=user.email)
    return {"url": url}


@router.post("/portal")
def create_portal_session(
    user: User = Depends(require_role("owner", "admin")),
):
    _require_billing_enabled()
    url = stripe_gateway.create_portal_session(tenant=user.tenant)
    return {"url": url}


@router.post("/webhook")
async def stripe_webhook(request: Request, db: DB):
    _require_billing_enabled()
    raw_body = await request.body()
    sig = request.headers.get("stripe-signature", "")
    if not verify_stripe_signature(raw_body, sig, settings.stripe_webhook_secret):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid Stripe signature")
    try:
        event = json.loads(raw_body.decode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid JSON payload") from exc
    return handle_stripe_event(db, event)
