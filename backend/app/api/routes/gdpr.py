"""GDPR compliance endpoints: tenant export, tenant deletion, per-visitor delete, and retention purge."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, select

from app.api.deps import DB, require_role
from app.integrations import mask_config
from app.models import (
    AuditLog,
    Chatbot,
    Conversation,
    Integration,
    KnowledgeDocument,
    Lead,
    Message,
    Tenant,
    UnansweredQuestion,
    User,
)
from app.schemas import RetentionUpdateRequest
from app.services.audit import record_audit_event

router = APIRouter(prefix="/gdpr", tags=["gdpr"])


def purge_tenant_retention(db, tenant: Tenant) -> int:
    """Delete conversations (and cascading messages) older than tenant.retention_days."""
    if not tenant.retention_days:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=int(tenant.retention_days))
    bot_ids = list(db.scalars(select(Chatbot.id).where(Chatbot.tenant_id == tenant.id)).all())
    if not bot_ids:
        return 0
    old_convs = list(
        db.scalars(
            select(Conversation).where(
                Conversation.chatbot_id.in_(bot_ids),
                Conversation.updated_at < cutoff,
            )
        ).all()
    )
    count = len(old_convs)
    for conv in old_convs:
        db.delete(conv)
    db.execute(
        delete(UnansweredQuestion).where(
            UnansweredQuestion.tenant_id == tenant.id,
            UnansweredQuestion.created_at < cutoff,
        )
    )
    db.commit()
    return count


@router.get("/export")
def export_tenant_data(
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner")),
):
    """Export all tenant-scoped data as JSON (integration secrets masked)."""
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found")

    bots = list(db.scalars(select(Chatbot).where(Chatbot.tenant_id == tenant.id)).all())
    bot_ids = [b.id for b in bots]
    users = list(db.scalars(select(User).where(User.tenant_id == tenant.id)).all())
    docs = list(db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.chatbot_id.in_(bot_ids))).all()) if bot_ids else []
    integrations = list(db.scalars(select(Integration).where(Integration.chatbot_id.in_(bot_ids))).all()) if bot_ids else []
    convs = list(db.scalars(select(Conversation).where(Conversation.chatbot_id.in_(bot_ids))).all()) if bot_ids else []
    conv_ids = [c.id for c in convs]
    messages = list(db.scalars(select(Message).where(Message.conversation_id.in_(conv_ids))).all()) if conv_ids else []
    leads = list(db.scalars(select(Lead).where(Lead.chatbot_id.in_(bot_ids))).all()) if bot_ids else []

    record_audit_event(
        db,
        tenant_id=tenant.id,
        actor=user,
        action="gdpr.export",
        target_type="tenant",
        target_id=tenant.id,
        request=request,
        commit=True,
    )

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "tenant": {
            "id": tenant.id,
            "name": tenant.name,
            "plan": tenant.plan,
            "retention_days": tenant.retention_days,
            "created_at": tenant.created_at.isoformat() if tenant.created_at else None,
        },
        "users": [
            {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active}
            for u in users
        ],
        "chatbots": [{"id": b.id, "name": b.name, "public_key": b.public_key} for b in bots],
        "knowledge_documents": [
            {"id": d.id, "chatbot_id": d.chatbot_id, "title": d.title, "source_type": d.source_type, "source": d.source}
            for d in docs
        ],
        "integrations": [
            {
                "id": i.id,
                "chatbot_id": i.chatbot_id,
                "type": i.type,
                "name": i.name,
                "config": mask_config(i.type, i.config or {}),
            }
            for i in integrations
        ],
        "conversations": [
            {
                "id": c.id,
                "chatbot_id": c.chatbot_id,
                "visitor_id": c.visitor_id,
                "status": c.status,
                "page_url": c.page_url,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in convs
        ],
        "messages": [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "content": m.content,
                "feedback_rating": m.feedback_rating,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
        "leads": [
            {
                "id": l.id,
                "chatbot_id": l.chatbot_id,
                "name": l.name,
                "email": l.email,
                "phone": l.phone,
                "note": l.note,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in leads
        ],
    }


@router.delete("/visitors/{visitor_id}")
def delete_visitor_data(
    visitor_id: str,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    """Delete all conversations, messages, leads, and unanswered records for a visitor across this tenant."""
    bot_ids = list(db.scalars(select(Chatbot.id).where(Chatbot.tenant_id == user.tenant_id)).all())
    if not bot_ids:
        return {"deleted_conversations": 0, "deleted_leads": 0}

    convs = list(
        db.scalars(
            select(Conversation).where(
                Conversation.chatbot_id.in_(bot_ids),
                Conversation.visitor_id == visitor_id,
            )
        ).all()
    )
    conv_ids = [c.id for c in convs]

    deleted_leads = 0
    if conv_ids:
        leads = list(db.scalars(select(Lead).where(Lead.conversation_id.in_(conv_ids))).all())
        deleted_leads = len(leads)
        for lead in leads:
            db.delete(lead)
        db.execute(delete(UnansweredQuestion).where(UnansweredQuestion.conversation_id.in_(conv_ids)))

    for conv in convs:
        db.delete(conv)

    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="gdpr.visitor_deleted",
        target_type="visitor",
        target_id=visitor_id,
        request=request,
        meta={"deleted_conversations": len(convs), "deleted_leads": deleted_leads},
    )
    db.commit()
    return {"deleted_conversations": len(convs), "deleted_leads": deleted_leads}


@router.delete("/tenant", status_code=204)
def delete_tenant_data(
    db: DB,
    user: User = Depends(require_role("owner")),
    confirm: str = Query(..., description="Must be 'DELETE' to confirm permanent workspace deletion"),
):
    if confirm != "DELETE":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Confirmation parameter confirm=DELETE is required")
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found")
    db.delete(tenant)
    db.commit()


@router.get("/retention")
def get_retention(db: DB, user: User = Depends(require_role("owner", "admin", "member"))):
    tenant = db.get(Tenant, user.tenant_id)
    return {"retention_days": tenant.retention_days if tenant else None}


@router.patch("/retention")
def update_retention(
    body: RetentionUpdateRequest,
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner")),
):
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found")
    tenant.retention_days = body.retention_days
    record_audit_event(
        db,
        tenant_id=tenant.id,
        actor=user,
        action="gdpr.retention_updated",
        target_type="tenant",
        target_id=tenant.id,
        request=request,
        meta={"retention_days": body.retention_days},
    )
    db.commit()
    return {"retention_days": tenant.retention_days}


@router.post("/purge")
def run_retention_purge(
    request: Request,
    db: DB,
    user: User = Depends(require_role("owner")),
):
    tenant = db.get(Tenant, user.tenant_id)
    if not tenant:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found")
    purged = purge_tenant_retention(db, tenant)
    record_audit_event(
        db,
        tenant_id=tenant.id,
        actor=user,
        action="gdpr.retention_purged",
        target_type="tenant",
        target_id=tenant.id,
        request=request,
        meta={"purged_conversations": purged},
        commit=True,
    )
    return {"purged_conversations": purged}
