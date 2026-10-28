from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, OwnedChatbot
from app.integrations import INTEGRATION_TYPES, mask_config, merge_config
from app.models import Integration
from app.schemas import IntegrationCreate, IntegrationOut, IntegrationUpdate

router = APIRouter(tags=["integrations"])


def _out(integration: Integration) -> IntegrationOut:
    out = IntegrationOut.model_validate(integration)
    out.config = mask_config(integration.type, integration.config or {})
    return out


def _validate(type_: str, config: dict) -> None:
    spec = INTEGRATION_TYPES.get(type_)
    if not spec:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown integration type '{type_}'")
    missing = [f["label"] for f in spec["fields"] if f.get("required") and not config.get(f["key"])]
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Missing: {', '.join(missing)}")


def _get(db, chatbot, integration_id) -> Integration:
    integration = db.get(Integration, integration_id)
    if not integration or integration.chatbot_id != chatbot.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Integration not found")
    return integration


@router.get("/integrations/types")
def integration_types(user: CurrentUser):
    return INTEGRATION_TYPES


@router.get("/chatbots/{chatbot_id}/integrations", response_model=list[IntegrationOut])
def list_integrations(chatbot: OwnedChatbot, db: DB):
    rows = db.scalars(
        select(Integration).where(Integration.chatbot_id == chatbot.id).order_by(Integration.created_at)
    ).all()
    return [_out(i) for i in rows]


@router.post("/chatbots/{chatbot_id}/integrations", response_model=IntegrationOut, status_code=201)
def create_integration(body: IntegrationCreate, chatbot: OwnedChatbot, db: DB):
    _validate(body.type, body.config)
    integration = Integration(chatbot_id=chatbot.id, **body.model_dump())
    integration.name = integration.name or INTEGRATION_TYPES[body.type]["label"]
    db.add(integration)
    db.commit()
    db.refresh(integration)
    return _out(integration)


@router.patch("/chatbots/{chatbot_id}/integrations/{integration_id}", response_model=IntegrationOut)
def update_integration(integration_id: str, body: IntegrationUpdate, chatbot: OwnedChatbot, db: DB):
    integration = _get(db, chatbot, integration_id)
    if body.config is not None:
        config = merge_config(integration.type, integration.config or {}, body.config)
        _validate(integration.type, config)
        integration.config = config
    if body.name is not None:
        integration.name = body.name
    if body.is_enabled is not None:
        integration.is_enabled = body.is_enabled
    db.commit()
    db.refresh(integration)
    return _out(integration)


@router.delete("/chatbots/{chatbot_id}/integrations/{integration_id}", status_code=204)
def delete_integration(integration_id: str, chatbot: OwnedChatbot, db: DB):
    db.delete(_get(db, chatbot, integration_id))
    db.commit()
