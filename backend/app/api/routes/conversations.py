import csv
import io
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.api.deps import DB, OwnedChatbot, require_role
from app.models import Chatbot, Conversation, IntegrationCall, Lead, Message, UnansweredQuestion, User
from app.schemas import (
    ConversationDetail,
    ConversationOut,
    IntegrationCallOut,
    LeadOut,
    MessageOut,
    UnansweredQuestionOut,
    UnansweredResolveRequest,
)

router = APIRouter(tags=["conversations"])


def _tenant_chatbot_ids(db, user) -> list[str]:
    return list(db.scalars(select(Chatbot.id).where(Chatbot.tenant_id == user.tenant_id)))


def _scope(db, user, chatbot_id: str | None) -> list[str]:
    ids = _tenant_chatbot_ids(db, user)
    if chatbot_id:
        if chatbot_id not in ids:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chatbot not found")
        return [chatbot_id]
    return ids


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    chatbot_id: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
):
    conversations = db.scalars(
        select(Conversation)
        .where(Conversation.chatbot_id.in_(_scope(db, user, chatbot_id)))
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    ids = [c.id for c in conversations]
    counts = dict(
        db.execute(
            select(Message.conversation_id, func.count())
            .where(Message.conversation_id.in_(ids), Message.role.in_(["user", "assistant"]))
            .group_by(Message.conversation_id)
        ).all()
    )
    result = []
    for c in conversations:
        out = ConversationOut.model_validate(c)
        out.message_count = counts.get(c.id, 0)
        last = db.scalar(
            select(Message.content)
            .where(Message.conversation_id == c.id, Message.role == "user")
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        out.last_message = (last or "")[:140]
        result.append(out)
    return result


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
):
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.chatbot_id not in _tenant_chatbot_ids(db, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    out = ConversationDetail.model_validate(conversation)
    out.message_count = len(conversation.messages)
    out.integration_calls = [IntegrationCallOut.model_validate(call) for call in conversation.integration_calls]
    return out


@router.get("/leads", response_model=list[LeadOut])
def list_leads(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    chatbot_id: str | None = None,
    limit: int = Query(100, le=500),
):
    return db.scalars(
        select(Lead)
        .where(Lead.chatbot_id.in_(_scope(db, user, chatbot_id)))
        .order_by(Lead.created_at.desc())
        .limit(limit)
    ).all()


@router.get("/leads/export")
def export_leads(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    chatbot_id: str | None = None,
):
    leads = db.scalars(
        select(Lead).where(Lead.chatbot_id.in_(_scope(db, user, chatbot_id))).order_by(Lead.created_at.desc())
    ).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["created_at", "name", "email", "phone", "note", "chatbot_id", "conversation_id"])
    for lead in leads:
        writer.writerow(
            [lead.created_at.isoformat(), lead.name, lead.email, lead.phone, lead.note, lead.chatbot_id, lead.conversation_id]
        )
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=leads.csv"},
    )


@router.get("/dashboard/stats")
def dashboard_stats(db: DB, user: User = Depends(require_role("owner", "admin", "member"))):
    ids = _tenant_chatbot_ids(db, user)
    conversation_ids = select(Conversation.id).where(Conversation.chatbot_id.in_(ids))
    calls = db.scalars(select(IntegrationCall).where(IntegrationCall.chatbot_id.in_(ids))).all()
    crm_types = {}
    integration_types = {}
    for call in calls:
        key = call.crm_type or (call.integration_name if call.integration_type == "crm_webhook" else call.integration_type)
        crm_types[key] = crm_types.get(key, 0) + 1
        integration_types[call.integration_type] = integration_types.get(call.integration_type, 0) + 1
    return {
        "chatbots": len(ids),
        "active_chatbots": db.scalar(
            select(func.count()).select_from(Chatbot).where(
                Chatbot.tenant_id == user.tenant_id,
                Chatbot.is_active.is_(True),
            )
        ),
        "conversations": db.scalar(select(func.count()).select_from(Conversation).where(Conversation.chatbot_id.in_(ids))),
        "messages": db.scalar(
            select(func.count()).select_from(Message).where(
                Message.conversation_id.in_(conversation_ids), Message.role == "user"
            )
        ),
        "leads": db.scalar(select(func.count()).select_from(Lead).where(Lead.chatbot_id.in_(ids))),
        "integration_calls": len(calls),
        "crm_types": [{"name": key, "count": value} for key, value in sorted(crm_types.items())],
        "integration_types": [{"name": key, "count": value} for key, value in sorted(integration_types.items())],
    }


@router.get("/integration-calls", response_model=list[IntegrationCallOut])
def list_integration_calls(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    chatbot_id: str | None = None,
    conversation_id: str | None = None,
    integration_id: str | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
):
    ids = _scope(db, user, chatbot_id)
    query = select(IntegrationCall).where(IntegrationCall.chatbot_id.in_(ids))
    if conversation_id:
        query = query.where(IntegrationCall.conversation_id == conversation_id)
    if integration_id:
        query = query.where(IntegrationCall.integration_id == integration_id)
    return db.scalars(query.order_by(IntegrationCall.created_at.desc()).limit(limit).offset(offset)).all()


@router.get("/dashboard/analytics")
def dashboard_analytics(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    days: int = Query(30, ge=7, le=90),
):
    """Return exact UTC-day buckets for all conversations and leads in this tenant."""
    if days not in (7, 30, 90):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "days must be one of 7, 30, or 90")
    chatbot_ids = _tenant_chatbot_ids(db, user)
    today = datetime.now(timezone.utc).date()
    start_date = today - timedelta(days=days - 1)
    start_at = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(today + timedelta(days=1), time.min, tzinfo=timezone.utc)

    if db.bind.dialect.name == "postgresql":
        conversation_day = func.date(func.timezone("UTC", Conversation.created_at))
        lead_day = func.date(func.timezone("UTC", Lead.created_at))
    else:
        conversation_day = func.date(Conversation.created_at)
        lead_day = func.date(Lead.created_at)

    conversation_counts = db.execute(
        select(conversation_day, func.count(Conversation.id))
        .where(
            Conversation.chatbot_id.in_(chatbot_ids),
            Conversation.created_at >= start_at,
            Conversation.created_at < end_at,
        )
        .group_by(conversation_day)
    ).all()
    lead_counts = db.execute(
        select(lead_day, func.count(Lead.id))
        .where(
            Lead.chatbot_id.in_(chatbot_ids),
            Lead.created_at >= start_at,
            Lead.created_at < end_at,
        )
        .group_by(lead_day)
    ).all()

    conversations_by_day = {str(day): count for day, count in conversation_counts}
    leads_by_day = {str(day): count for day, count in lead_counts}
    daily = []
    for offset in range(days):
        day = (start_date + timedelta(days=offset)).isoformat()
        daily.append(
            {
                "date": day,
                "conversations": conversations_by_day.get(day, 0),
                "leads": leads_by_day.get(day, 0),
            }
        )

    return {
        "days": days,
        "start_date": start_date.isoformat(),
        "end_date": today.isoformat(),
        "daily": daily,
        "total_conversations": sum(row["conversations"] for row in daily),
        "total_leads": sum(row["leads"] for row in daily),
    }


@router.get("/chatbots/{chatbot_id}/feedback", response_model=list[MessageOut])
def list_chatbot_feedback(
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    rating: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    stmt = (
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.chatbot_id == chatbot.id, Message.feedback_rating.is_not(None))
    )
    if rating in ("up", "down"):
        stmt = stmt.where(Message.feedback_rating == rating)
    stmt = stmt.order_by(Message.feedback_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


@router.get("/chatbots/{chatbot_id}/unanswered", response_model=list[UnansweredQuestionOut])
def list_unanswered_questions(
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    resolved: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    stmt = select(UnansweredQuestion).where(UnansweredQuestion.chatbot_id == chatbot.id)
    if resolved is not None:
        stmt = stmt.where(UnansweredQuestion.resolved.is_(resolved))
    stmt = stmt.order_by(UnansweredQuestion.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


@router.patch("/unanswered/{question_id}", response_model=UnansweredQuestionOut)
def resolve_unanswered_question(
    question_id: str,
    body: UnansweredResolveRequest,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    item = db.get(UnansweredQuestion, question_id)
    if not item or item.tenant_id != user.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    item.resolved = body.resolved
    db.commit()
    db.refresh(item)
    return item
