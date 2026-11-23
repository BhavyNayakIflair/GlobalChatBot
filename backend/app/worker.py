"""Background worker process and task handlers.

Run with:
    python -m app.worker
"""

import logging
import signal
import sys
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedder
from app.ai.knowledge import add_document, chunks_needing_embedding, embed_chunks, fetch_url
from app.core.jobs import (
    JOB_QUEUE_KEY,
    process_next_queued_job,
    register_handler,
    update_job_progress,
)
from app.integrations.crm import push_lead
from app.integrations.email import send_email
from app.models import IntegrationCall
from app.models.job import Job

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("worker")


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
    config = job.payload.get("config") or {}
    payload = job.payload.get("payload") or {}
    update_job_progress(db, job.id, 40)

    success = push_lead(config, payload)
    _update_call(db, job, "success" if success else "failed", "" if success else "CRM webhook delivery failed")
    if not success:
        raise RuntimeError(f"CRM webhook delivery failed to {config.get('url')}")
    return {"delivered": True}


def handle_email_notification(db: Session, job: Job) -> dict:
    config = job.payload.get("config") or {}
    subject = job.payload.get("subject", "Notification")
    body = job.payload.get("body", "")
    update_job_progress(db, job.id, 40)

    success = send_email(config, subject, body)
    _update_call(db, job, "success" if success else "failed", "" if success else "Email notification delivery failed")
    if not success:
        raise RuntimeError("Email notification delivery failed via SMTP")
    return {"sent": True}


def _update_call(db: Session, job: Job, status: str, error: str = "") -> None:
    conversation_id = job.payload.get("conversation_id")
    if not conversation_id:
        return
    call = db.scalar(select(IntegrationCall).where(
        IntegrationCall.conversation_id == conversation_id,
        IntegrationCall.integration_id == job.payload.get("integration_id"),
        IntegrationCall.status == "queued",
    ).order_by(IntegrationCall.created_at.desc()))
    if call:
        call.status, call.error_message = status, error
        db.commit()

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


# Register all standard job handlers
register_handler("url_crawl", handle_url_crawl)
register_handler("file_ingestion", handle_file_ingestion)
register_handler("crm_webhook", handle_crm_webhook)
register_handler("email_notification", handle_email_notification)
register_handler("reindex_embeddings", handle_reindex_embeddings)


def run_worker_loop():
    """Continuously poll Redis queue for jobs and execute them."""
    logger.info("Worker started, listening on Redis queue: %s", JOB_QUEUE_KEY)
    running = True

    def stop_signal(sig, frame):
        nonlocal running
        logger.info("Received stop signal, shutting down worker...")
        running = False

    signal.signal(signal.SIGINT, stop_signal)
    signal.signal(signal.SIGTERM, stop_signal)

    while running:
        did_work = process_next_queued_job(timeout=2)
        if not did_work:
            time.sleep(0.5)


if __name__ == "__main__":
    run_worker_loop()
