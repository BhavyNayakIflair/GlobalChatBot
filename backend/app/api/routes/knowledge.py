import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select

from app.ai.knowledge import add_document, fetch_url, html_to_text
from app.api.deps import DB, OwnedChatbot, require_role
from app.core.safe_http import UnsafeURLError
from app.models import KnowledgeChunk, KnowledgeDocument, User
from app.schemas import KnowledgeDocumentDetail, KnowledgeDocumentOut, KnowledgeTextCreate, KnowledgeUrlCreate

router = APIRouter(prefix="/chatbots/{chatbot_id}/knowledge", tags=["knowledge"])

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
TEXT_EXTENSIONS = (".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm")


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
def list_documents(chatbot: OwnedChatbot, db: DB, user: User = Depends(require_role("owner", "admin", "member"))):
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
    ).all()
    return [_out(d, counts.get(d.id, 0)) for d in docs]


@router.post("/text", response_model=KnowledgeDocumentOut, status_code=201)
def add_text(
    body: KnowledgeTextCreate,
    chatbot: OwnedChatbot,
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
):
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
    doc = add_document(db, chatbot.id, body.title or title or body.url, text, source_type="url", source=body.url)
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
    if not name.lower().endswith(TEXT_EXTENSIONS):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Supported file types: {', '.join(TEXT_EXTENSIONS)}")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File larger than 5 MB")
    text = raw.decode("utf-8", errors="ignore")
    if name.lower().endswith((".html", ".htm")):
        text = html_to_text(text)[1]
    if not text.strip():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File is empty")
    doc = add_document(db, chatbot.id, title or name, text, source_type="file", source=name)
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
