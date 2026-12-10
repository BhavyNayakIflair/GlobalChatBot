"""Token estimation, cost calculation, usage logging, and tenant quota enforcement."""

import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.observability import LLM_TOKENS
from app.models.tenant import Tenant
from app.models.usage import UsageLog

logger = logging.getLogger(__name__)

# Rates per 1,000,000 tokens (USD)
MODEL_PRICING: dict[str, tuple[float, float]] = {
    # (prompt_rate_per_1m, completion_rate_per_1m)
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "claude-3-5-sonnet-20241022": (3.00, 15.00),
    "claude-3-5-haiku-20241022": (0.80, 4.00),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-1.5-pro": (1.25, 5.00),
}


def estimate_tokens(text: str) -> int:
    """Fast, dependency-free token estimator (~4 characters per token)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def calculate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Calculate estimated USD cost for an LLM turn."""
    pricing = MODEL_PRICING.get(model, (0.20, 0.80))
    prompt_cost = (prompt_tokens / 1_000_000) * pricing[0]
    completion_cost = (completion_tokens / 1_000_000) * pricing[1]
    return round(prompt_cost + completion_cost, 6)


def record_usage(
    db: Session,
    tenant_id: str,
    chatbot_id: str,
    conversation_id: str | None,
    provider: str,
    model: str,
    prompt_text: str,
    reply_text: str,
) -> UsageLog:
    """Log token counts and estimated cost into the usage_logs table."""
    p_tokens = estimate_tokens(prompt_text)
    c_tokens = estimate_tokens(reply_text)
    total = p_tokens + c_tokens
    cost = calculate_cost(model, p_tokens, c_tokens)

    log = UsageLog(
        tenant_id=tenant_id,
        chatbot_id=chatbot_id,
        conversation_id=conversation_id,
        provider=provider,
        model=model,
        prompt_tokens=p_tokens,
        completion_tokens=c_tokens,
        total_tokens=total,
        cost_usd=cost,
    )
    db.add(log)
    db.commit()
    LLM_TOKENS.labels(provider=provider, model=model, kind="prompt").inc(p_tokens)
    LLM_TOKENS.labels(provider=provider, model=model, kind="completion").inc(c_tokens)
    return log


class PoliteLimitError(HTTPException):
    def __init__(self, detail: str, *, code: str = "quota_exceeded"):
        super().__init__(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail)
        self.code = code


def check_tenant_quota(db: Session, tenant_id: str, chatbot_id: str | None = None) -> None:
    """Verify tenant and chatbot have not exceeded their daily/monthly usage quotas."""
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        return

    now = datetime.now(timezone.utc)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # 1. Daily message count
    daily_count = db.scalar(
        select(func.count(UsageLog.id)).where(
            UsageLog.tenant_id == tenant_id,
            UsageLog.created_at >= start_of_day,
        )
    ) or 0

    if daily_count >= tenant.daily_message_quota:
        raise PoliteLimitError(
            "This chat has reached its daily message limit. Please try again later.",
            code="quota_exceeded",
        )

    if chatbot_id:
        bot_daily_count = db.scalar(
            select(func.count(UsageLog.id)).where(
                UsageLog.chatbot_id == chatbot_id,
                UsageLog.created_at >= start_of_day,
            )
        ) or 0
        if bot_daily_count >= settings.chatbot_daily_message_quota:
            raise PoliteLimitError(
                "This chat has reached its daily message limit. Please try again later.",
                code="quota_exceeded",
            )

    # 2. Monthly token usage
    monthly_tokens = db.scalar(
        select(func.sum(UsageLog.total_tokens)).where(
            UsageLog.tenant_id == tenant_id,
            UsageLog.created_at >= start_of_month,
        )
    ) or 0

    if monthly_tokens >= tenant.monthly_token_quota:
        raise PoliteLimitError(
            "This chat has reached its monthly usage limit. Please try again later.",
            code="quota_exceeded",
        )

    if settings.billing_enabled:
        from app.services.billing import get_plan_limits

        limits = get_plan_limits(tenant.plan)
        monthly_messages = db.scalar(
            select(func.count(UsageLog.id)).where(
                UsageLog.tenant_id == tenant_id,
                UsageLog.created_at >= start_of_month,
            )
        ) or 0
        if monthly_messages >= limits["messages_per_month"]:
            raise PoliteLimitError(
                "This workspace has reached its monthly plan message limit. Please try again later.",
                code="quota_exceeded",
            )
