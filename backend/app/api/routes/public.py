"""Unauthenticated endpoints called by the embeddable widget on customer websites."""

import json
import ipaddress
import logging
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.engine import ChatEngine
from app.api.deps import DB
from app.core.config import settings
from app.core.widget_token import generate_widget_token, verify_widget_token

# ... (keep existing imports above)

from app.core.database import SessionLocal
from app.core.rate_limit import limiter
from app.models import Chatbot, Conversation, Message
from app.schemas import ChatRequest, ChatResponse, MessageOut, WidgetConfig
from app.services.notifications import notify_conversation_started
from app.services.usage import check_tenant_quota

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
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many messages, please slow down")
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
    # Load chatbot first
    chatbot = load_public_chatbot(db, public_key, request)
    # Generate a short‑lived signed token for the widget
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
        MessageOut(id=m.id, role=m.role, content=m.content, meta={}, created_at=m.created_at)
        for m in db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id, Message.role.in_(["user", "assistant"]))
            .order_by(Message.created_at)
        )
    ]


@router.post("/chatbots/{public_key}/chat", response_model=ChatResponse)
async def chat(public_key: str, body: ChatRequest, request: Request, db: DB):
    """Non-streaming chat, handy for server-to-server integrations and simple clients."""
    chatbot = load_public_chatbot(db, public_key, request)
    _require_widget_token(request, chatbot)

    text = _check_message(body, request, chatbot)
    _verify_turnstile(body, request)
    conversation = _get_or_create_conversation(db, chatbot, body, request)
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
            yield _sse({"type": "start", "conversation_id": conversation_id})
            async for event in ChatEngine(session, bot, conv).astream_reply(text):
                yield _sse(event)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )




def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"
