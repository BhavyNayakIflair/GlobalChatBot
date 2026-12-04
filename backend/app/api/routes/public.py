"""Unauthenticated endpoints called by the embeddable widget on customer websites."""

import asyncio
import json
import ipaddress
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.engine import ChatEngine
from app.api.deps import DB
from app.core.cache import get_cached_bot_config, set_cached_bot_config
from app.core.config import settings
from app.core.widget_token import generate_widget_token, verify_widget_token

from app.core.database import SessionLocal
from app.core.rate_limit import limiter
from app.models import Chatbot, Conversation, Integration, Message, UnansweredQuestion
from app.schemas import ChatRequest, ChatResponse, MessageFeedbackRequest, MessageOut, WidgetConfig
from app.services.notifications import notify_conversation_started, notify_message_created
from app.services.usage import PoliteLimitError, check_tenant_quota

router = APIRouter(prefix="/public", tags=["public widget"])
logger = logging.getLogger(__name__)


def _origin_host(request: Request) -> str | None:
    origin = request.headers.get("origin") or request.headers.get("referer")
    try:
        return urlparse(origin).hostname if origin else None
    except ValueError:
        return None


def _domain_allowed(chatbot: Chatbot, host: str | None) -> bool:
    allowed = chatbot.allowed_domains or []
    if not allowed:
        return settings.app_env == "development"
    if host is None:
        return False
    if host in ("localhost", "127.0.0.1"):
        return settings.app_env == "development" or host in allowed
    return any(host == d or (d.startswith("*.") and host.endswith(d[1:])) or host.endswith("." + d) for d in allowed)


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer

    trusted = []
    for value in settings.trusted_proxy_ips:
        try:
            trusted.append(ipaddress.ip_network(value, strict=False))
        except ValueError:
            continue
    if not any(peer_ip in network for network in trusted):
        return str(peer_ip)

    forwarded = request.headers.get("x-forwarded-for", "")
    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    try:
        addresses = [ipaddress.ip_address(value) for value in chain]
    except ValueError:
        return str(peer_ip)
    for address in reversed(addresses):
        if not any(address in network for network in trusted):
            return str(address)
    return str(addresses[0]) if addresses else str(peer_ip)


def _require_widget_token(request: Request, chatbot: Chatbot) -> str:
    candidates = [request.headers.get("X-Widget-Token")]
    authorization = request.headers.get("Authorization", "")
    scheme, _, bearer_token = authorization.partition(" ")
    if scheme.lower() == "bearer":
        candidates.append(bearer_token.strip())

    tokens = [token for token in candidates if token]
    if not tokens:
        logger.info("Widget request missing token for chatbot %s", chatbot.id)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A valid widget token is required")
    for token in tokens:
        if verify_widget_token(token) == chatbot.public_key:
            return token
    logger.info("Widget request has invalid or expired token for chatbot %s", chatbot.id)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired widget token")


def _verify_turnstile(body: ChatRequest, request: Request) -> None:
    if not settings.turnstile_secret_key:
        return
    if not body.captcha_token:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Please complete the security check.")
    payload = {"secret": settings.turnstile_secret_key, "response": body.captcha_token}
    client_ip = _client_ip(request)
    if client_ip != "unknown":
        payload["remoteip"] = client_ip
    try:
        response = httpx.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data=payload,
            timeout=5,
        )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError):
        logger.exception("Turnstile verification request failed")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The security check is temporarily unavailable. Please try again.",
        ) from None
    if not isinstance(result, dict):
        logger.error("Turnstile verification returned an invalid response")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The security check is temporarily unavailable. Please try again.",
        )
    origin_host = _origin_host(request)
    verified_host = str(result.get("hostname") or "").lower()
    if not result.get("success") or (origin_host and verified_host != origin_host.lower()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Please complete the security check.")


def load_public_chatbot(db: Session, public_key: str, request: Request) -> Chatbot:
    chatbot = db.scalar(select(Chatbot).where(Chatbot.public_key == public_key))
    if not chatbot or not chatbot.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chatbot not found")
    if not _domain_allowed(chatbot, _origin_host(request)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This website is not allowed to use this chatbot")
    return chatbot


def _check_message(body: ChatRequest, request: Request, chatbot: Chatbot) -> str:
    client = _client_ip(request)
    if not limiter.allow(f"{chatbot.public_key}:{client}"):
        raise PoliteLimitError("Too many messages, please slow down.", code="rate_limited")
    text = body.message.strip()
    if not text or len(text) > settings.max_message_length:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Message is empty or too long")
    return text


def _get_or_create_conversation(db: Session, chatbot: Chatbot, body: ChatRequest, request: Request) -> Conversation:
    if body.conversation_id:
        conversation = db.get(Conversation, body.conversation_id)
        if conversation and conversation.chatbot_id == chatbot.id and conversation.visitor_id == body.visitor_id:
            if body.page_url:
                conversation.page_url = body.page_url
            return conversation
    conversation = Conversation(
        chatbot_id=chatbot.id,
        visitor_id=body.visitor_id,
        page_url=body.page_url,
        meta={**body.metadata, "user_agent": request.headers.get("user-agent", "")[:300]},
    )
    db.add(conversation)
    db.commit()
    notify_conversation_started(db, chatbot, conversation)
    db.commit()
    return conversation


@router.get("/chatbots/{public_key}/config", response_model=WidgetConfig)
def widget_config(public_key: str, request: Request, db: DB):
    cached = get_cached_bot_config(public_key)
    if cached:
        # Enforce allowed_domains and is_active from cached config
        if not cached.get("is_active", True):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Chatbot not found")
        dummy = Chatbot(allowed_domains=cached.get("allowed_domains") or [], is_active=True)
        if not _domain_allowed(dummy, _origin_host(request)):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This website is not allowed to use this chatbot")
        return WidgetConfig(
            name=cached["name"],
            welcome_message=cached["welcome_message"],
            suggested_questions=cached["suggested_questions"],
            theme=cached["theme"],
            widget_token=generate_widget_token(public_key),
            turnstile_site_key=settings.turnstile_site_key or None,
        )

    chatbot = load_public_chatbot(db, public_key, request)
    set_cached_bot_config(
        public_key,
        {
            "name": chatbot.name,
            "welcome_message": chatbot.welcome_message,
            "suggested_questions": chatbot.suggested_questions or [],
            "theme": chatbot.theme or {},
            "allowed_domains": chatbot.allowed_domains or [],
            "is_active": chatbot.is_active,
        },
    )
    token = generate_widget_token(chatbot.public_key)
    return WidgetConfig(
        name=chatbot.name,
        welcome_message=chatbot.welcome_message,
        suggested_questions=chatbot.suggested_questions or [],
        theme=chatbot.theme or {},
        widget_token=token,
        turnstile_site_key=settings.turnstile_site_key or None,
    )


@router.get("/chatbots/{public_key}/conversations/{conversation_id}", response_model=list[MessageOut])
def conversation_history(public_key: str, conversation_id: str, visitor_id: str, request: Request, db: DB):
    """Restore the chat when the visitor navigates to another page."""
    chatbot = load_public_chatbot(db, public_key, request)
    _require_widget_token(request, chatbot)

    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.chatbot_id != chatbot.id or conversation.visitor_id != visitor_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return [
        MessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            meta={"human_agent": True, "agent_name": (m.meta or {}).get("agent_name", "")} if (m.meta or {}).get("human_agent") else {},
            feedback_rating=m.feedback_rating,
            feedback_comment=m.feedback_comment or "",
            created_at=m.created_at,
        )
        for m in db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id, Message.role.in_(["user", "assistant"]))
            .order_by(Message.created_at)
        )
    ]


@router.get("/chatbots/{public_key}/conversations/{conversation_id}/events")
async def conversation_events(
    public_key: str,
    conversation_id: str,
    visitor_id: str,
    request: Request,
    db: DB,
    after_id: str | None = None,
    wait_seconds: int = Query(0, ge=0, le=15),
):
    """Poll/long-poll for new human-agent replies and takeover state on a conversation."""
    chatbot = load_public_chatbot(db, public_key, request)
    _require_widget_token(request, chatbot)

    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.chatbot_id != chatbot.id or conversation.visitor_id != visitor_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")

    def _fetch_after() -> tuple[Conversation, list[Message]]:
        with SessionLocal() as s:
            conv = s.get(Conversation, conversation_id)
            rows = list(
                s.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id, Message.role.in_(["user", "assistant"]))
                    .order_by(Message.created_at.asc())
                ).all()
            )
            if after_id:
                idx = next((i for i, m in enumerate(rows) if m.id == after_id), None)
                if idx is not None:
                    rows = rows[idx + 1 :]
            return conv, rows

    conv, rows = _fetch_after()
    deadline = asyncio.get_running_loop().time() + wait_seconds
    while wait_seconds > 0 and not rows and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(0.5)
        conv, rows = _fetch_after()

    return {
        "bot_paused": bool(conv.bot_paused) if conv else False,
        "status": conv.status if conv else "open",
        "messages": [
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                meta={"human_agent": True, "agent_name": (m.meta or {}).get("agent_name", "")} if (m.meta or {}).get("human_agent") else {},
                feedback_rating=m.feedback_rating,
                feedback_comment=m.feedback_comment or "",
                created_at=m.created_at,
            )
            for m in rows
        ],
    }


@router.post("/chatbots/{public_key}/messages/{message_id}/feedback")
def submit_message_feedback(
    public_key: str,
    message_id: str,
    body: MessageFeedbackRequest,
    request: Request,
    db: DB,
):
    """Allow widget visitors to submit thumbs up/down feedback on assistant replies."""
    chatbot = load_public_chatbot(db, public_key, request)
    _require_widget_token(request, chatbot)

    msg = db.get(Message, message_id)
    if not msg or msg.role != "assistant":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    conv = db.get(Conversation, msg.conversation_id)
    if not conv or conv.chatbot_id != chatbot.id or conv.visitor_id != body.visitor_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")

    msg.feedback_rating = body.rating
    msg.feedback_comment = body.comment.strip()
    msg.feedback_at = datetime.now(timezone.utc)

    if body.rating == "down" and chatbot.tenant_id:
        prev_user = db.scalar(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.role == "user",
                Message.created_at <= msg.created_at,
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        question_text = (prev_user.content if prev_user else msg.content)[:1000]
        existing = db.scalar(
            select(UnansweredQuestion).where(
                UnansweredQuestion.message_id == msg.id,
                UnansweredQuestion.reason == "thumbs_down",
            )
        )
        if not existing and question_text:
            db.add(
                UnansweredQuestion(
                    tenant_id=chatbot.tenant_id,
                    chatbot_id=chatbot.id,
                    conversation_id=conv.id,
                    message_id=msg.id,
                    question=question_text,
                    reason="thumbs_down",
                )
            )

    db.commit()
    return {"ok": True, "rating": msg.feedback_rating}


@router.post("/chatbots/{public_key}/chat", response_model=ChatResponse)
async def chat(public_key: str, body: ChatRequest, request: Request, db: DB):
    """Non-streaming chat, handy for server-to-server integrations and simple clients."""
    chatbot = load_public_chatbot(db, public_key, request)
    _require_widget_token(request, chatbot)

    text = _check_message(body, request, chatbot)
    _verify_turnstile(body, request)
    conversation = _get_or_create_conversation(db, chatbot, body, request)
    if conversation.bot_paused:
        user_msg = Message(conversation_id=conversation.id, role="user", content=text)
        db.add(user_msg)
        conversation.updated_at = datetime.now(timezone.utc)
        db.commit()
        integrations = list(db.scalars(select(Integration).where(Integration.chatbot_id == chatbot.id)).all())
        notify_message_created(db, chatbot, conversation, integrations, user_msg)
        db.commit()
        return ChatResponse(conversation_id=conversation.id, message_id=user_msg.id, reply="", sources=[])

    reply, done = "", {}
    async for event in ChatEngine(db, chatbot, conversation).astream_reply(text):
        if event["type"] == "delta":
            reply += event["text"]
        elif event["type"] == "done":
            done = event
    return ChatResponse(
        conversation_id=conversation.id, message_id=done["message_id"], reply=reply.strip(), sources=done["sources"]
    )


@router.post("/chatbots/{public_key}/chat/stream")
async def chat_stream(public_key: str, body: ChatRequest, request: Request, db: DB):
    """Server-Sent Events stream used by the website widget."""
    chatbot = load_public_chatbot(db, public_key, request)
    _require_widget_token(request, chatbot)

    text = _check_message(body, request, chatbot)
    _verify_turnstile(body, request)
    if chatbot.tenant_id:
        check_tenant_quota(db, chatbot.tenant_id, chatbot.id)
    conversation = _get_or_create_conversation(db, chatbot, body, request)
    chatbot_id, conversation_id = chatbot.id, conversation.id

    async def events():
        # Own session: the request-scoped one may be closed before the stream finishes.
        with SessionLocal() as session:
            bot = session.get(Chatbot, chatbot_id)
            conv = session.get(Conversation, conversation_id)
            yield _sse({"type": "start", "conversation_id": conversation_id, "bot_paused": bool(conv.bot_paused)})
            if conv.bot_paused:
                user_msg = Message(conversation_id=conv.id, role="user", content=text)
                session.add(user_msg)
                conv.updated_at = datetime.now(timezone.utc)
                session.commit()
                integrations = list(session.scalars(select(Integration).where(Integration.chatbot_id == bot.id)).all())
                notify_message_created(session, bot, conv, integrations, user_msg)
                session.commit()
                yield _sse({"type": "paused", "bot_paused": True})
                yield _sse({"type": "done", "message_id": user_msg.id, "sources": [], "bot_paused": True})
                return
            async for event in ChatEngine(session, bot, conv).astream_reply(text):
                yield _sse(event)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )




def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"
