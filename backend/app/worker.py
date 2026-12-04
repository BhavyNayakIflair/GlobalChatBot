"""Background worker process and task handlers.

Run with:
    python -m app.worker
"""

import logging
import signal
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.ai.knowledge import add_document, chunks_needing_embedding, embed_chunks, fetch_url
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.jobs import (
    JOB_QUEUE_KEY,
    clear_worker_heartbeat,
    process_next_queued_job,
    record_worker_heartbeat,
    register_handler,
    sweep_due_jobs,
    update_job_progress,
)
from app.integrations import decrypt_integration_config
from app.integrations.crm import deliver_webhook
from app.integrations.delivery import DeliveryResult
from app.integrations.email import send_email_detailed
from app.models import Chatbot, Conversation, Integration, IntegrationCall
from app.models.job import Job
from app.services.notifications import dispatch_webhook_event

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("worker")


def _load_decrypted_config(db: Session, job: Job, integration_type: str) -> tuple[Integration | None, dict]:
    integration_id = job.payload.get("integration_id")
    if integration_id:
        integration = db.get(Integration, integration_id)
        if not integration:
            raise RuntimeError(f"Integration {integration_id} no longer exists")
        return integration, decrypt_integration_config(integration.type, integration.config or {})
    # Legacy fallback (e.g. pre-migration jobs)
    return None, decrypt_integration_config(integration_type, job.payload.get("config") or {})


def _update_call(db: Session, job: Job, result: DeliveryResult) -> None:
    call_id = job.payload.get("integration_call_id")
    call = db.get(IntegrationCall, call_id) if call_id else None
    if not call:
        conversation_id = job.payload.get("conversation_id")
        if conversation_id:
            call = db.scalar(
                select(IntegrationCall)
                .where(
                    IntegrationCall.conversation_id == conversation_id,
                    IntegrationCall.integration_id == job.payload.get("integration_id"),
                    IntegrationCall.status.in_(["queued", "failed"]),
                )
                .order_by(IntegrationCall.created_at.desc())
            )
    if call:
        call.status = "success" if result.ok else "failed"
        call.status_code = result.status_code
        call.latency_ms = result.latency_ms
        call.error_code = result.error_code
        call.error_message = "" if result.ok else result.error_message
        if result.response_preview:
            call.response_meta = {**(call.response_meta or {}), "preview": result.response_preview}
        db.commit()


# --- Job Handlers ---


def handle_url_crawl(db: Session, job: Job) -> dict:
    url = job.payload.get("url")
    chatbot_id = job.chatbot_id or job.payload.get("chatbot_id")
    if not url or not chatbot_id:
        raise ValueError("Missing url or chatbot_id in job payload")

    logger.info("Crawling URL for chatbot %s: %s", chatbot_id, url)
    update_job_progress(db, job.id, 20)

    title, text = fetch_url(url)
    update_job_progress(db, job.id, 50)

    doc_title = title or job.payload.get("title") or url
    doc = add_document(db, chatbot_id, doc_title, text, source_type="url", source=url)
    update_job_progress(db, job.id, 90)

    return {"document_id": doc.id, "chunks_count": len(doc.chunks), "title": doc.title}


def handle_file_ingestion(db: Session, job: Job) -> dict:
    chatbot_id = job.chatbot_id or job.payload.get("chatbot_id")
    title = job.payload.get("title", "Untitled Document")
    content = job.payload.get("content", "")
    source_type = job.payload.get("source_type", "text")
    source = job.payload.get("source", "")

    if not chatbot_id or not content:
        raise ValueError("Missing chatbot_id or content in file ingestion payload")

    update_job_progress(db, job.id, 30)
    doc = add_document(db, chatbot_id, title, content, source_type=source_type, source=source)
    update_job_progress(db, job.id, 90)

    return {"document_id": doc.id, "chunks_count": len(doc.chunks), "title": doc.title}


def handle_crm_webhook(db: Session, job: Job) -> dict:
    _integration, config = _load_decrypted_config(db, job, "crm_webhook")
    payload = job.payload.get("payload") or {}
    update_job_progress(db, job.id, 40)

    result = deliver_webhook(config, payload)
    _update_call(db, job, result)
    if not result.ok:
        raise RuntimeError(result.error_message or "CRM webhook delivery failed")
    return {"delivered": True, "status_code": result.status_code, "latency_ms": result.latency_ms}


def handle_email_notification(db: Session, job: Job) -> dict:
    _integration, config = _load_decrypted_config(db, job, "email")
    subject = job.payload.get("subject", "Notification")
    body = job.payload.get("body", "")
    update_job_progress(db, job.id, 40)

    result = send_email_detailed(config, subject, body)
    _update_call(db, job, result)
    if not result.ok:
        raise RuntimeError(result.error_message or "Email notification delivery failed via SMTP")
    return {"sent": True, "latency_ms": result.latency_ms}


def handle_reindex_embeddings(db: Session, job: Job) -> dict:
    chatbot_id = job.chatbot_id or job.payload.get("chatbot_id")
    embedder = get_embedder()
    if not embedder:
        raise RuntimeError("No active embedder configured")

    chunks = chunks_needing_embedding(db, embedder, chatbot_id)
    total = len(chunks)
    if total == 0:
        return {"reindexed": 0}

    batch_size = 50
    reindexed = 0
    for i in range(0, total, batch_size):
        batch = chunks[i : i + batch_size]
        ok = embed_chunks(batch, embedder)
        if not ok:
            raise RuntimeError(f"Failed embedding batch starting at {i}")
        db.commit()
        reindexed += len(batch)
        progress = int((reindexed / total) * 90)
        update_job_progress(db, job.id, progress)

    return {"reindexed": reindexed}


def sweep_idle_conversations(limit: int = 50) -> int:
    """Emit conversation.ended for open conversations idle past the configured timeout."""
    timeout_minutes = settings.conversation_idle_timeout_minutes
    if timeout_minutes <= 0:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    ended = 0
    with SessionLocal() as db:
        convs = list(
            db.scalars(
                select(Conversation)
                .where(Conversation.status == "open", Conversation.updated_at <= cutoff)
                .order_by(Conversation.updated_at.asc())
                .limit(limit)
            ).all()
        )
        for conv in convs:
            meta = dict(conv.meta or {})
            if meta.get("ended_event_sent"):
                continue
            chatbot = db.get(Chatbot, conv.chatbot_id)
            if not chatbot:
                continue
            integrations = list(
                db.scalars(select(Integration).where(Integration.chatbot_id == chatbot.id)).all()
            )
            meta["ended_event_sent"] = True
            conv.meta = meta
            conv.status = "closed"
            dispatch_webhook_event(
                db,
                chatbot,
                integrations,
                event="conversation.ended",
                entity_id=conv.id,
                conversation_id=conv.id,
                data={
                    "conversation_id": conv.id,
                    "visitor_id": conv.visitor_id,
                    "page_url": conv.page_url,
                    "reason": "idle_timeout",
                },
            )
            db.commit()
            ended += 1
    return ended


# Register all standard job handlers
register_handler("url_crawl", handle_url_crawl)
register_handler("file_ingestion", handle_file_ingestion)
register_handler("crm_webhook", handle_crm_webhook)
register_handler("email_notification", handle_email_notification)
register_handler("reindex_embeddings", handle_reindex_embeddings)


def run_worker_loop() -> None:
    """Continuously poll Redis queue for jobs, sweep pending/retryable jobs, and emit heartbeats."""
    logger.info("Worker started, listening on Redis queue: %s", JOB_QUEUE_KEY)
    running = True

    def stop_signal(_sig, _frame):
        nonlocal running
        logger.info("Received stop signal, finishing current job and shutting down...")
        running = False

    signal.signal(signal.SIGINT, stop_signal)
    signal.signal(signal.SIGTERM, stop_signal)

    last_sweep = 0.0
    try:
        while running:
            record_worker_heartbeat()
            did_work = process_next_queued_job(timeout=2)
            now = time.monotonic()
            if now - last_sweep >= 5.0:
                last_sweep = now
                try:
                    sweep_due_jobs(process_directly_if_no_redis=True)
                    sweep_idle_conversations()
                except Exception:
                    logger.exception("Sweeper iteration failed")
            if not did_work and running:
                time.sleep(0.5)
    finally:
        clear_worker_heartbeat()
        logger.info("Worker stopped cleanly.")


if __name__ == "__main__":
    run_worker_loop()
