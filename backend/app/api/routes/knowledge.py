from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select

from app.ai.knowledge import add_document, fetch_url
from app.ai.parsers import FileValidationError, extract_document_text
from app.api.deps import DB, OwnedChatbot, require_role
from app.core.config import settings
from app.core.jobs import enqueue_job
from app.core.safe_http import UnsafeURLError
from app.models import KnowledgeChunk, KnowledgeDocument, User
from app.schemas import (
    JobOut,
    KnowledgeDocumentDetail,
    KnowledgeDocumentOut,
    KnowledgeSyncScheduleUpdate,
    KnowledgeTextCreate,
    KnowledgeUrlCreate,
)
from app.services.billing import enforce_knowledge_limit

router = APIRouter(prefix="/chatbots/{chatbot_id}/knowledge", tags=["knowledge"])


def _out(doc: KnowledgeDocument, chunk_count: int, detail: bool = False):
    schema = KnowledgeDocumentDetail if detail else KnowledgeDocumentOut
    out = schema.model_validate(doc)
    out.chunk_count = chunk_count
    out.characters = len(doc.content)
    return out


def _get_doc(db, chatbot, document_id) -> KnowledgeDocument:
    doc = db.get(KnowledgeDocument, document_id)
    if not doc or doc.chatbot_id != chatbot.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.get("", response_model=list[KnowledgeDocumentOut])
def list_documents(
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    counts = dict(
        db.execute(
            select(KnowledgeChunk.document_id, func.count())
            .where(KnowledgeChunk.chatbot_id == chatbot.id)
            .group_by(KnowledgeChunk.document_id)
        ).all()
    )
    docs = db.scalars(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.chatbot_id == chatbot.id)
        .order_by(KnowledgeDocument.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [_out(d, counts.get(d.id, 0)) for d in docs]


@router.post("/text", response_model=KnowledgeDocumentOut, status_code=201)
def add_text(
    body: KnowledgeTextCreate,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    enforce_knowledge_limit(db, user.tenant, len(body.content.encode("utf-8")))
    doc = add_document(db, chatbot.id, body.title, body.content)
    return _out(doc, len(doc.chunks))


@router.post("/url", response_model=KnowledgeDocumentOut, status_code=201)
def add_url(
    body: KnowledgeUrlCreate,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    try:
        title, text = fetch_url(body.url)
    except (httpx.HTTPError, UnsafeURLError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Could not fetch URL: {exc}") from exc
    if not text.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No readable text found at that URL")
    doc = add_document(
        db,
        chatbot.id,
        body.title or title or body.url,
        text,
        source_type="url",
        source=body.url,
        sync_interval_hours=body.sync_interval_hours,
        meta={"url": body.url},
    )
    return _out(doc, len(doc.chunks))


@router.post("/file", response_model=KnowledgeDocumentOut, status_code=201)
async def add_file(
    chatbot: OwnedChatbot,
    db: DB,
    file: UploadFile = File(...),
    title: str = Form(""),
    user: User = Depends(require_role("owner", "admin")),
):
    name = file.filename or "upload.txt"
    max_bytes = settings.knowledge_max_upload_bytes
    raw = await file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"File larger than {max_bytes // (1024 * 1024)} MB",
        )
    enforce_knowledge_limit(db, user.tenant, len(raw))
    try:
        text, extraction_meta = extract_document_text(name, raw)
    except FileValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if not text.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No readable text found in file")
    doc = add_document(db, chatbot.id, title or name, text, source_type="file", source=name, meta=extraction_meta)
    return _out(doc, len(doc.chunks))


@router.post("/{document_id}/resync", response_model=JobOut, status_code=202)
def resync_document(
    document_id: str,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    doc = _get_doc(db, chatbot, document_id)
    if doc.source_type != "url" or not doc.source:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only URL knowledge sources can be re-synced")
    return enqueue_job(
        db,
        job_type="url_crawl",
        payload={
            "url": doc.source,
            "title": doc.title,
            "chatbot_id": chatbot.id,
            "document_id": doc.id,
            "sync_interval_hours": doc.sync_interval_hours,
        },
        tenant_id=chatbot.tenant_id,
        chatbot_id=chatbot.id,
        max_retries=3,
    )


@router.patch("/{document_id}/schedule", response_model=KnowledgeDocumentOut)
def update_sync_schedule(
    document_id: str,
    body: KnowledgeSyncScheduleUpdate,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    doc = _get_doc(db, chatbot, document_id)
    if doc.source_type != "url":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Sync schedule is only supported for URL sources")
    doc.sync_interval_hours = body.sync_interval_hours
    doc.next_sync_at = (
        datetime.now(timezone.utc) + timedelta(hours=body.sync_interval_hours)
        if body.sync_interval_hours
        else None
    )
    db.commit()
    db.refresh(doc)
    return _out(doc, len(doc.chunks))


@router.get("/{document_id}", response_model=KnowledgeDocumentDetail)
def get_document(
    document_id: str,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
):
    doc = _get_doc(db, chatbot, document_id)
    return _out(doc, len(doc.chunks), detail=True)


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
    db.delete(_get_doc(db, chatbot, document_id))
    db.commit()
