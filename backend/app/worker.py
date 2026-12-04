"""Background worker process and task handlers.

Run with:
    python -m app.worker
"""

import base64
import logging
import signal
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.crawler import crawl_website
from app.ai.embeddings import get_embedder
from app.ai.knowledge import add_document, chunks_needing_embedding, embed_chunks, fetch_url
from app.ai.parsers import extract_document_text
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.jobs import (
    JOB_QUEUE_KEY,
    clear_worker_heartbeat,
    enqueue_job,
    process_next_queued_job,
    record_worker_heartbeat,
    register_handler,
    sweep_due_jobs,
    update_job_progress,
)
from app.core.observability import INTEGRATION_DELIVERIES, configure_logging, init_sentry
from app.integrations import decrypt_integration_config
from app.integrations.crm import deliver_webhook
from app.integrations.delivery import DeliveryResult
from app.integrations.email import send_email_detailed
from app.models import Chatbot, Conversation, Integration, IntegrationCall, KnowledgeDocument, Tenant
from app.services.notifications import dispatch_webhook_event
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

    crawl_site = bool(job.payload.get("crawl_site"))
    max_pages = int(job.payload.get("max_pages") or settings.crawl_max_pages)
    max_depth = int(job.payload.get("max_depth") or settings.crawl_max_depth)
    sync_interval = job.payload.get("sync_interval_hours")
    existing_doc_id = job.payload.get("document_id")
    existing_doc = db.get(KnowledgeDocument, existing_doc_id) if existing_doc_id else None

    logger.info("Crawling URL for chatbot %s (crawl_site=%s): %s", chatbot_id, crawl_site, url)
    update_job_progress(db, job.id, 15)

    if crawl_site and not existing_doc:
        pages = crawl_website(url, max_pages=max_pages, max_depth=max_depth, use_sitemap=True)
        if not pages:
            raise RuntimeError("No readable pages found while crawling website")
        doc_ids = []
        total_chunks = 0
        for idx, page in enumerate(pages, start=1):
            doc = add_document(
                db,
                chatbot_id,
                page.title or page.url,
                page.text,
                source_type="url",
                source=page.url,
                sync_interval_hours=sync_interval,
                meta={"crawled_from": url, "url": page.url},
            )
            doc_ids.append(doc.id)
            total_chunks += len(doc.chunks)
            update_job_progress(db, job.id, 15 + int((idx / len(pages)) * 80))
        return {
            "document_id": doc_ids[0],
            "document_ids": doc_ids,
            "pages_crawled": len(pages),
            "chunks_count": total_chunks,
        }

    title, text = fetch_url(url)
    if not text.strip():
        raise RuntimeError("No readable text found at that URL")
    update_job_progress(db, job.id, 55)

    doc_title = title or job.payload.get("title") or url
    doc = add_document(
        db,
        chatbot_id,
        doc_title,
        text,
        source_type="url",
        source=url,
        sync_interval_hours=sync_interval if sync_interval is not None else (existing_doc.sync_interval_hours if existing_doc else None),
        meta={"url": url},
        existing_doc=existing_doc,
    )
    update_job_progress(db, job.id, 90)

    return {"document_id": doc.id, "chunks_count": len(doc.chunks), "title": doc.title}


def handle_file_ingestion(db: Session, job: Job) -> dict:
    chatbot_id = job.chatbot_id or job.payload.get("chatbot_id")
    title = job.payload.get("title", "Untitled Document")
    content = job.payload.get("content", "")
    content_b64 = job.payload.get("content_b64", "")
    filename = job.payload.get("filename") or job.payload.get("source") or "upload.txt"
    source_type = job.payload.get("source_type", "text")
    source = job.payload.get("source", "")
    extraction_meta: dict = {}

    if not chatbot_id or (not content and not content_b64):
        raise ValueError("Missing chatbot_id or content in file ingestion payload")

    update_job_progress(db, job.id, 25)
    if content_b64:
        raw = base64.b64decode(content_b64.encode("ascii"))
        content, extraction_meta = extract_document_text(filename, raw)
        if not content.strip():
            raise ValueError("No readable text could be extracted from file")

    update_job_progress(db, job.id, 60)
    doc = add_document(
        db,
        chatbot_id,
        title,
        content,
        source_type=source_type,
        source=source,
        meta=extraction_meta,
    )
    update_job_progress(db, job.id, 90)

    return {
        "document_id": doc.id,
        "chunks_count": len(doc.chunks),
        "title": doc.title,
        "duplicate": bool((doc.meta or {}).get("duplicate_skipped")),
    }


def handle_crm_webhook(db: Session, job: Job) -> dict:
    _integration, config = _load_decrypted_config(db, job, "crm_webhook")
    payload = job.payload.get("payload") or {}
    update_job_progress(db, job.id, 40)

    result = deliver_webhook(config, payload)
    _update_call(db, job, result)
    INTEGRATION_DELIVERIES.labels(integration_type="crm_webhook", status="success" if result.ok else "failed").inc()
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
    INTEGRATION_DELIVERIES.labels(integration_type="email", status="success" if result.ok else "failed").inc()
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


def sweep_due_knowledge_syncs(limit: int = 20) -> int:
    """Enqueue url_crawl jobs for knowledge documents whose scheduled re-sync is due."""
    now = datetime.now(timezone.utc)
    enqueued = 0
    with SessionLocal() as db:
        docs = list(
            db.scalars(
                select(KnowledgeDocument)
                .where(
                    KnowledgeDocument.source_type == "url",
                    KnowledgeDocument.sync_interval_hours.is_not(None),
                    KnowledgeDocument.next_sync_at.is_not(None),
                    KnowledgeDocument.next_sync_at <= now,
                )
                .order_by(KnowledgeDocument.next_sync_at.asc())
                .limit(limit)
            ).all()
        )
        for doc in docs:
            bot = db.get(Chatbot, doc.chatbot_id)
            if not bot:
                continue
            doc.next_sync_at = now + timedelta(hours=int(doc.sync_interval_hours or 24))
            db.commit()
            enqueue_job(
                db,
                job_type="url_crawl",
                payload={
                    "url": doc.source,
                    "title": doc.title,
                    "chatbot_id": doc.chatbot_id,
                    "document_id": doc.id,
                    "sync_interval_hours": doc.sync_interval_hours,
                },
                tenant_id=bot.tenant_id,
                chatbot_id=doc.chatbot_id,
                max_retries=3,
            )
            enqueued += 1
    return enqueued


def sweep_retention_purge() -> int:
    """Purge expired conversations for tenants with retention_days configured."""
    from app.api.routes.gdpr import purge_tenant_retention

    purged = 0
    with SessionLocal() as db:
        tenants = list(db.scalars(select(Tenant).where(Tenant.retention_days.is_not(None))).all())
        for tenant in tenants:
            purged += purge_tenant_retention(db, tenant)
    return purged


# Register all standard job handlers
register_handler("url_crawl", handle_url_crawl)
register_handler("file_ingestion", handle_file_ingestion)
register_handler("crm_webhook", handle_crm_webhook)
register_handler("email_notification", handle_email_notification)
register_handler("reindex_embeddings", handle_reindex_embeddings)


def run_worker_loop() -> None:
    """Continuously poll Redis queue for jobs, sweep pending/retryable jobs, and emit heartbeats."""
    configure_logging()
    init_sentry()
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
                    sweep_due_knowledge_syncs()
                    sweep_retention_purge()
                except Exception:
                    logger.exception("Sweeper iteration failed")
            if not did_work and running:
                time.sleep(0.5)
    finally:
        clear_worker_heartbeat()
        logger.info("Worker stopped cleanly.")


if __name__ == "__main__":
    run_worker_loop()
