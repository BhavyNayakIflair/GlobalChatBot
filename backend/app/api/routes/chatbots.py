from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from app.ai.providers import PROVIDER_METADATA, PROVIDERS, provider_has_key, resolve_model_name, resolve_provider_name
from app.ai.providers.resilience import is_model_allowed_for_plan
from app.ai.tools import builtin_tools
from app.api.deps import DB, OwnedChatbot, require_role
from app.core.cache import invalidate_bot_config
from app.core.config import settings
from app.core.security import generate_public_key
from app.core.widget_assets import widget_script_url
from app.models import Chatbot, User
from app.models.chatbot import DEFAULT_THEME
from app.schemas import ChatbotCreate, ChatbotOut, ChatbotUpdate
from app.services.audit import record_audit_event
from app.services.billing import enforce_bot_limit

router = APIRouter(prefix="/chatbots", tags=["chatbots"])


def _normalise_domains(domains: list[str]) -> list[str]:
    cleaned = []
    for d in domains:
        d = d.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        if d and d not in cleaned:
            cleaned.append(d)
    return cleaned


@router.get("", response_model=list[ChatbotOut])
def list_chatbots(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return db.scalars(
        select(Chatbot)
        .where(Chatbot.tenant_id == user.tenant_id)
        .order_by(Chatbot.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()


@router.post("", response_model=ChatbotOut, status_code=201)
def create_chatbot(
    body: ChatbotCreate,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    enforce_bot_limit(db, user.tenant)
    data = body.model_dump(exclude_none=True)
    effective_provider = resolve_provider_name(data.get("llm_provider"))
    effective_model = resolve_model_name(effective_provider, data.get("llm_model"))
    if not is_model_allowed_for_plan(user.tenant.plan, effective_provider, effective_model):
        from fastapi import HTTPException, status
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Model '{effective_model}' is not included in your '{user.tenant.plan}' plan.",
        )
    data["allowed_domains"] = _normalise_domains(data.get("allowed_domains", []))
    data["theme"] = {**DEFAULT_THEME, **data.get("theme", {})}
    chatbot = Chatbot(tenant_id=user.tenant_id, **data)
    db.add(chatbot)
    db.commit()
    db.refresh(chatbot)
    return chatbot


@router.get("/options")
def chatbot_options(user: User = Depends(require_role("owner", "admin", "member"))):
    """Choices for the admin UI: providers, tools and the platform defaults."""
    return {
        "providers": list(PROVIDERS),
        "provider_details": [
            {
                "name": name,
                **PROVIDER_METADATA.get(name, {"label": name}),
                "configured": provider_has_key(name),
            }
            for name in PROVIDERS
        ],
        "default_provider": resolve_provider_name(None),
        "default_model": PROVIDER_METADATA.get(resolve_provider_name(None), {}).get("model", settings.default_llm_model),
        "tools": [
            {
                "name": t.name,
                "label": t.label or t.name,
                "description": t.description,
                "requires_integration": t.requires_integration,
            }
            for t in builtin_tools()
        ],
    }


@router.get("/{chatbot_id}", response_model=ChatbotOut)
def get_chatbot(chatbot: OwnedChatbot, user: User = Depends(require_role("owner", "admin", "member"))):
    return chatbot


@router.patch("/{chatbot_id}", response_model=ChatbotOut)
def update_chatbot(
    body: ChatbotUpdate,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    data = body.model_dump(exclude_unset=True)
    if "llm_provider" in data or "llm_model" in data:
        next_provider = resolve_provider_name(data.get("llm_provider", chatbot.llm_provider))
        next_model = resolve_model_name(next_provider, data.get("llm_model", chatbot.llm_model))
        if not is_model_allowed_for_plan(user.tenant.plan, next_provider, next_model):
            from fastapi import HTTPException, status
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Model '{next_model}' is not included in your '{user.tenant.plan}' plan.",
            )
    if "allowed_domains" in data:
        data["allowed_domains"] = _normalise_domains(data["allowed_domains"] or [])
    if "theme" in data:
        data["theme"] = {**DEFAULT_THEME, **(chatbot.theme or {}), **(data["theme"] or {})}
    for key, value in data.items():
        setattr(chatbot, key, value)
    db.commit()
    db.refresh(chatbot)
    invalidate_bot_config(chatbot.public_key)
    return chatbot


@router.post("/{chatbot_id}/rotate-key", response_model=ChatbotOut)
def rotate_public_key(
    chatbot: OwnedChatbot,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    old_key = chatbot.public_key
    chatbot.public_key = generate_public_key()
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="chatbot.key_rotated",
        target_type="chatbot",
        target_id=chatbot.id,
        request=request,
    )
    db.commit()
    db.refresh(chatbot)
    invalidate_bot_config(old_key)
    return chatbot


@router.delete("/{chatbot_id}", status_code=204)
def delete_chatbot(
    chatbot: OwnedChatbot,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    old_key = chatbot.public_key
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="chatbot.deleted",
        target_type="chatbot",
        target_id=chatbot.id,
        request=request,
        meta={"name": chatbot.name},
    )
    db.delete(chatbot)
    db.commit()
    invalidate_bot_config(old_key)


@router.get("/{chatbot_id}/embed")
def embed_code(chatbot: OwnedChatbot, user: User = Depends(require_role("owner", "admin", "member"))):
    """The snippet a customer pastes into their website."""
    base = settings.public_base_url.rstrip("/")
    script_url = widget_script_url(base)
    snippet = (
        f'<script src="{script_url}" '
        f'data-bot-key="{chatbot.public_key}" data-api-url="{base}" defer></script>'
    )
    return {"snippet": snippet, "public_key": chatbot.public_key, "api_url": base}
