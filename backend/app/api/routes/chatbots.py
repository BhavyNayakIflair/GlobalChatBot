from fastapi import APIRouter
from sqlalchemy import select

from app.ai.providers import PROVIDER_METADATA, PROVIDERS, provider_has_key, resolve_provider_name
from app.ai.tools import builtin_tools
from app.api.deps import DB, CurrentUser, OwnedChatbot
from app.core.config import settings
from app.core.security import generate_public_key
from app.core.widget_assets import widget_script_url
from app.models import Chatbot
from app.models.chatbot import DEFAULT_THEME
from app.schemas import ChatbotCreate, ChatbotOut, ChatbotUpdate

router = APIRouter(prefix="/chatbots", tags=["chatbots"])


def _normalise_domains(domains: list[str]) -> list[str]:
    cleaned = []
    for d in domains:
        d = d.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
        if d and d not in cleaned:
            cleaned.append(d)
    return cleaned


@router.get("", response_model=list[ChatbotOut])
def list_chatbots(db: DB, user: CurrentUser):
    return db.scalars(
        select(Chatbot).where(Chatbot.tenant_id == user.tenant_id).order_by(Chatbot.created_at.desc())
    ).all()


@router.post("", response_model=ChatbotOut, status_code=201)
def create_chatbot(body: ChatbotCreate, db: DB, user: CurrentUser):
    data = body.model_dump(exclude_none=True)
    data["allowed_domains"] = _normalise_domains(data.get("allowed_domains", []))
    data["theme"] = {**DEFAULT_THEME, **data.get("theme", {})}
    chatbot = Chatbot(tenant_id=user.tenant_id, **data)
    db.add(chatbot)
    db.commit()
    db.refresh(chatbot)
    return chatbot


@router.get("/options")
def chatbot_options(user: CurrentUser):
    """Choices for the admin UI: providers, tools and the platform defaults."""
    return {
        # Keep `providers` as names for API compatibility; richer metadata is
        # available in `provider_details` for selector UIs.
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
def get_chatbot(chatbot: OwnedChatbot):
    return chatbot


@router.patch("/{chatbot_id}", response_model=ChatbotOut)
def update_chatbot(body: ChatbotUpdate, chatbot: OwnedChatbot, db: DB):
    data = body.model_dump(exclude_unset=True)
    if "allowed_domains" in data:
        data["allowed_domains"] = _normalise_domains(data["allowed_domains"] or [])
    if "theme" in data:
        data["theme"] = {**DEFAULT_THEME, **(chatbot.theme or {}), **(data["theme"] or {})}
    for key, value in data.items():
        setattr(chatbot, key, value)
    db.commit()
    db.refresh(chatbot)
    return chatbot


@router.post("/{chatbot_id}/rotate-key", response_model=ChatbotOut)
def rotate_public_key(chatbot: OwnedChatbot, db: DB):
    chatbot.public_key = generate_public_key()
    db.commit()
    db.refresh(chatbot)
    return chatbot


@router.delete("/{chatbot_id}", status_code=204)
def delete_chatbot(chatbot: OwnedChatbot, db: DB):
    db.delete(chatbot)
    db.commit()


@router.get("/{chatbot_id}/embed")
def embed_code(chatbot: OwnedChatbot):
    """The snippet a customer pastes into their website."""
    base = settings.public_base_url.rstrip("/")
    script_url = widget_script_url(base)
    snippet = (
        f'<script src="{script_url}" '
        f'data-bot-key="{chatbot.public_key}" data-api-url="{base}" defer></script>'
    )
    return {"snippet": snippet, "public_key": chatbot.public_key, "api_url": base}
