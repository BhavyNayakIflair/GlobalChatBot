import csv
import io
from collections import Counter
from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.api.deps import DB, OwnedChatbot, require_role
from app.models import Chatbot, Conversation, Integration, IntegrationCall, Lead, Message, UnansweredQuestion, UsageLog, User
from app.schemas import (
    AgentReplyRequest,
    ConversationDetail,
    ConversationOut,
    ConversationUpdateRequest,
    IntegrationCallOut,
    LeadOut,
    MessageOut,
    UnansweredQuestionOut,
    UnansweredResolveRequest,
)
from app.services.notifications import notify_handoff, notify_message_created

router = APIRouter(tags=["conversations"])


def _csv_cell(value) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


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
    status_filter: str | None = Query(default=None, alias="status"),
    assigned_user_id: str | None = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
):
    stmt = select(Conversation).where(Conversation.chatbot_id.in_(_scope(db, user, chatbot_id)))
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)
    if assigned_user_id:
        stmt = stmt.where(Conversation.assigned_user_id == assigned_user_id)
    conversations = db.scalars(stmt.order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)).all()
    ids = [c.id for c in conversations]
    counts = dict(
        db.execute(
            select(Message.conversation_id, func.count())
            .where(Message.conversation_id.in_(ids), Message.role.in_(["user", "assistant"]))
            .group_by(Message.conversation_id)
        ).all()
    ) if ids else {}

    # Single batched query to avoid N+1 per-conversation lookup for last user message
    last_messages: dict[str, str] = {}
    if ids:
        user_msgs = db.execute(
            select(Message.conversation_id, Message.content)
            .where(Message.conversation_id.in_(ids), Message.role == "user")
            .order_by(Message.conversation_id, Message.created_at.desc())
        ).all()
        for cid, content in user_msgs:
            if cid not in last_messages:
                last_messages[cid] = (content or "")[:140]

    result = []
    for c in conversations:
        out = ConversationOut.model_validate(c)
        out.message_count = counts.get(c.id, 0)
        out.last_message = last_messages.get(c.id, "")
        result.append(out)
    return result


@router.get("/conversations/export")
def export_conversations(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    chatbot_id: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
):
    stmt = select(Conversation).where(Conversation.chatbot_id.in_(_scope(db, user, chatbot_id)))
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)
    convs = db.scalars(stmt.order_by(Conversation.created_at.desc())).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["id", "chatbot_id", "visitor_id", "status", "bot_paused", "assigned_user_id", "page_url", "created_at", "updated_at"]
    )
    for c in convs:
        writer.writerow(
            [
                _csv_cell(c.id),
                _csv_cell(c.chatbot_id),
                _csv_cell(c.visitor_id),
                _csv_cell(c.status),
                _csv_cell(c.bot_paused),
                _csv_cell(c.assigned_user_id or ""),
                _csv_cell(c.page_url),
                _csv_cell(c.created_at.isoformat() if c.created_at else ""),
                _csv_cell(c.updated_at.isoformat() if c.updated_at else ""),
            ]
        )
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=conversations.csv"},
    )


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


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def update_conversation(
    conversation_id: str,
    body: ConversationUpdateRequest,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
):
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.chatbot_id not in _tenant_chatbot_ids(db, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")

    if body.status is not None:
        conversation.status = body.status

    if "assigned_user_id" in body.model_fields_set:
        if body.assigned_user_id:
            assignee = db.get(User, body.assigned_user_id)
            if not assignee or assignee.tenant_id != user.tenant_id:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Assignee not found in workspace")
            conversation.assigned_user_id = assignee.id
        else:
            conversation.assigned_user_id = None

    was_paused = bool(conversation.bot_paused)
    if body.bot_paused is not None:
        conversation.bot_paused = body.bot_paused

    if not was_paused and conversation.bot_paused:
        meta = dict(conversation.meta or {})
        if not meta.get("handoff"):
            meta["handoff"] = True
            conversation.meta = meta
            chatbot = db.get(Chatbot, conversation.chatbot_id)
            if chatbot:
                integrations = list(db.scalars(select(Integration).where(Integration.chatbot_id == chatbot.id)).all())
                notify_handoff(
                    db,
                    chatbot,
                    conversation,
                    integrations,
                    summary=f"Human takeover initiated by {user.full_name or user.email}",
                )

    db.commit()
    db.refresh(conversation)
    out = ConversationOut.model_validate(conversation)
    out.message_count = len(conversation.messages)
    return out


@router.post("/conversations/{conversation_id}/reply", response_model=MessageOut, status_code=201)
def reply_as_agent(
    conversation_id: str,
    body: AgentReplyRequest,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
):
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.chatbot_id not in _tenant_chatbot_ids(db, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")

    if body.pause_bot:
        conversation.bot_paused = True
    if not conversation.assigned_user_id:
        conversation.assigned_user_id = user.id
    conversation.updated_at = datetime.now(timezone.utc)

    msg = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=body.content.strip(),
        meta={
            "human_agent": True,
            "agent_id": user.id,
            "agent_name": user.full_name or user.email,
        },
    )
    db.add(msg)
    db.flush()

    chatbot = db.get(Chatbot, conversation.chatbot_id)
    if chatbot:
        integrations = list(db.scalars(select(Integration).where(Integration.chatbot_id == chatbot.id)).all())
        notify_message_created(db, chatbot, conversation, integrations, msg)

    db.commit()
    db.refresh(msg)
    return msg


@router.get("/leads", response_model=list[LeadOut])
def list_leads(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    chatbot_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return db.scalars(
        select(Lead)
        .where(Lead.chatbot_id.in_(_scope(db, user, chatbot_id)))
        .order_by(Lead.created_at.desc())
        .limit(limit)
        .offset(offset)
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
            [
                _csv_cell(lead.created_at.isoformat()),
                _csv_cell(lead.name),
                _csv_cell(lead.email),
                _csv_cell(lead.phone),
                _csv_cell(lead.note),
                _csv_cell(lead.chatbot_id),
                _csv_cell(lead.conversation_id),
            ]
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
    chatbot_id: str | None = None,
):
    """Return exact UTC-day buckets and rich analytics for conversations, leads, tokens, cost, feedback, and integrations."""
    if days not in (7, 30, 90):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "days must be one of 7, 30, or 90")
    chatbot_ids = _scope(db, user, chatbot_id)
    today = datetime.now(timezone.utc).date()
    start_date = today - timedelta(days=days - 1)
    start_at = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(today + timedelta(days=1), time.min, tzinfo=timezone.utc)

    def _day_expr(col):
        if db.bind.dialect.name == "postgresql":
            return func.date(func.timezone("UTC", col))
        return func.date(col)

    conv_day = _day_expr(Conversation.created_at)
    lead_day = _day_expr(Lead.created_at)
    msg_day = _day_expr(Message.created_at)
    usage_day = _day_expr(UsageLog.created_at)

    conversation_counts = db.execute(
        select(conv_day, func.count(Conversation.id))
        .where(Conversation.chatbot_id.in_(chatbot_ids), Conversation.created_at >= start_at, Conversation.created_at < end_at)
        .group_by(conv_day)
    ).all() if chatbot_ids else []

    lead_counts = db.execute(
        select(lead_day, func.count(Lead.id))
        .where(Lead.chatbot_id.in_(chatbot_ids), Lead.created_at >= start_at, Lead.created_at < end_at)
        .group_by(lead_day)
    ).all() if chatbot_ids else []

    message_counts = db.execute(
        select(msg_day, func.count(Message.id))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.chatbot_id.in_(chatbot_ids),
            Message.role == "user",
            Message.created_at >= start_at,
            Message.created_at < end_at,
        )
        .group_by(msg_day)
    ).all() if chatbot_ids else []

    usage_rows = db.execute(
        select(usage_day, func.coalesce(func.sum(UsageLog.total_tokens), 0), func.coalesce(func.sum(UsageLog.cost_usd), 0.0))
        .where(UsageLog.chatbot_id.in_(chatbot_ids), UsageLog.created_at >= start_at, UsageLog.created_at < end_at)
        .group_by(usage_day)
    ).all() if chatbot_ids else []

    conversations_by_day = {str(day): int(count) for day, count in conversation_counts}
    leads_by_day = {str(day): int(count) for day, count in lead_counts}
    messages_by_day = {str(day): int(count) for day, count in message_counts}
    tokens_by_day = {str(day): int(toks or 0) for day, toks, _cost in usage_rows}
    cost_by_day = {str(day): round(float(cost or 0.0), 6) for day, _toks, cost in usage_rows}

    daily = []
    for offset in range(days):
        day = (start_date + timedelta(days=offset)).isoformat()
        daily.append(
            {
                "date": day,
                "conversations": conversations_by_day.get(day, 0),
                "leads": leads_by_day.get(day, 0),
                "messages": messages_by_day.get(day, 0),
                "tokens": tokens_by_day.get(day, 0),
                "cost_usd": cost_by_day.get(day, 0.0),
            }
        )

    total_convs = sum(r["conversations"] for r in daily)
    total_leads = sum(r["leads"] for r in daily)
    total_msgs = sum(r["messages"] for r in daily)
    total_tokens = sum(r["tokens"] for r in daily)
    total_cost = round(sum(r["cost_usd"] for r in daily), 6)

    unanswered_count = (
        db.scalar(
            select(func.count(UnansweredQuestion.id)).where(
                UnansweredQuestion.chatbot_id.in_(chatbot_ids),
                UnansweredQuestion.created_at >= start_at,
                UnansweredQuestion.created_at < end_at,
            )
        )
        or 0
    ) if chatbot_ids else 0

    fb_rows = db.execute(
        select(Message.feedback_rating, func.count(Message.id))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.chatbot_id.in_(chatbot_ids),
            Message.feedback_rating.is_not(None),
            Message.created_at >= start_at,
            Message.created_at < end_at,
        )
        .group_by(Message.feedback_rating)
    ).all() if chatbot_ids else []
    fb_map = dict(fb_rows)
    fb_up = int(fb_map.get("up", 0))
    fb_down = int(fb_map.get("down", 0))
    fb_total = fb_up + fb_down

    call_rows = db.execute(
        select(IntegrationCall.status, func.count(IntegrationCall.id))
        .where(
            IntegrationCall.chatbot_id.in_(chatbot_ids),
            IntegrationCall.created_at >= start_at,
            IntegrationCall.created_at < end_at,
        )
        .group_by(IntegrationCall.status)
    ).all() if chatbot_ids else []
    call_map = dict(call_rows)
    int_success = int(call_map.get("success", 0))
    int_failed = int(call_map.get("failed", 0))
    int_total = int_success + int_failed

    # Per-bot breakdown
    bots = db.scalars(select(Chatbot).where(Chatbot.id.in_(chatbot_ids))).all() if chatbot_ids else []
    conv_per_bot = dict(
        db.execute(
            select(Conversation.chatbot_id, func.count(Conversation.id))
            .where(Conversation.chatbot_id.in_(chatbot_ids), Conversation.created_at >= start_at, Conversation.created_at < end_at)
            .group_by(Conversation.chatbot_id)
        ).all()
    ) if chatbot_ids else {}
    lead_per_bot = dict(
        db.execute(
            select(Lead.chatbot_id, func.count(Lead.id))
            .where(Lead.chatbot_id.in_(chatbot_ids), Lead.created_at >= start_at, Lead.created_at < end_at)
            .group_by(Lead.chatbot_id)
        ).all()
    ) if chatbot_ids else {}
    usage_per_bot = {
        bid: (int(toks or 0), round(float(cost or 0.0), 6))
        for bid, toks, cost in (
            db.execute(
                select(
                    UsageLog.chatbot_id,
                    func.coalesce(func.sum(UsageLog.total_tokens), 0),
                    func.coalesce(func.sum(UsageLog.cost_usd), 0.0),
                )
                .where(UsageLog.chatbot_id.in_(chatbot_ids), UsageLog.created_at >= start_at, UsageLog.created_at < end_at)
                .group_by(UsageLog.chatbot_id)
            ).all()
            if chatbot_ids
            else []
        )
    }

    by_bot = [
        {
            "chatbot_id": b.id,
            "name": b.name,
            "conversations": int(conv_per_bot.get(b.id, 0)),
            "leads": int(lead_per_bot.get(b.id, 0)),
            "tokens": usage_per_bot.get(b.id, (0, 0.0))[0],
            "cost_usd": usage_per_bot.get(b.id, (0, 0.0))[1],
        }
        for b in bots
    ]

    # Top visitor questions in the selected period
    recent_questions = list(
        db.scalars(
            select(Message.content)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Conversation.chatbot_id.in_(chatbot_ids),
                Message.role == "user",
                Message.created_at >= start_at,
                Message.created_at < end_at,
            )
            .order_by(Message.created_at.desc())
            .limit(500)
        ).all()
    ) if chatbot_ids else []
    q_counts = Counter(q.strip()[:120] for q in recent_questions if q and len(q.strip()) >= 6)
    top_questions = [{"question": q, "count": cnt} for q, cnt in q_counts.most_common(8)]

    return {
        "days": days,
        "start_date": start_date.isoformat(),
        "end_date": today.isoformat(),
        "daily": daily,
        "total_conversations": total_convs,
        "total_leads": total_leads,
        "totals": {
            "conversations": total_convs,
            "messages": total_msgs,
            "leads": total_leads,
            "tokens": total_tokens,
            "cost_usd": total_cost,
            "lead_conversion_rate": round((total_leads / total_convs) * 100, 1) if total_convs else 0.0,
            "unanswered_count": unanswered_count,
            "unanswered_rate": round((unanswered_count / total_msgs) * 100, 1) if total_msgs else 0.0,
            "feedback_up": fb_up,
            "feedback_down": fb_down,
            "feedback_score": round((fb_up / fb_total) * 100, 1) if fb_total else None,
            "integration_total": int_total,
            "integration_success": int_success,
            "integration_success_rate": round((int_success / int_total) * 100, 1) if int_total else None,
        },
        "by_bot": by_bot,
        "top_questions": top_questions,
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
