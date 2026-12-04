"""Knowledge base ingestion (chunking, embedding, URL/HTML extraction) and retrieval.

Retrieval is hybrid by default: pgvector cosine search over chunk embeddings plus BM25 keyword
scoring, merged with reciprocal rank fusion. Keyword search catches exact names, SKUs and codes;
vectors catch paraphrases ("cost" vs "pricing"). If embedding fails, chat falls back to BM25.
"""

import hashlib
import logging
import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any, Protocol

import httpx
from sqlalchemy import Float, func, or_, select, text
from sqlalchemy.orm import Session

from app.ai.embeddings import Embedder, get_embedder
from app.core.config import settings
from app.core.safe_http import UnsafeURLError, safe_request
from app.models import KnowledgeChunk, KnowledgeDocument

logger = logging.getLogger(__name__)

CHUNK_SIZE = 900
CHUNK_OVERLAP = 120

STOPWORDS = set(
    "a an and are as at be but by can do does for from has have how i if in is it its me my of on or "
    "our so than that the their them then there these they this to us was we what when where which "
    "who why will with you your".split()
)
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _stem(token: str) -> str:
    """Tiny suffix stripper so 'prices', 'pricing' and 'price' match each other."""
    if len(token) <= 4:
        return token
    if token.endswith("ies"):
        return token[:-3] + "y"
    for suffix in ("ing", "es", "ed", "s", "e"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split on paragraph and heading boundaries, preserving heading hierarchy for context."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    current_headings: dict[int, str] = {}

    for para in paragraphs:
        # Check if first line of paragraph is a heading
        first_line = para.split("\n", 1)[0].strip()
        h_match = HEADING_RE.match(first_line)
        if h_match:
            if current:
                chunks.append(current)
                current = ""
            level = len(h_match.group(1))
            heading_title = h_match.group(2).strip()
            # Clear any deeper heading levels
            current_headings = {k: v for k, v in current_headings.items() if k < level}
            current_headings[level] = heading_title


        breadcrumb = " > ".join(current_headings[k] for k in sorted(current_headings))
        prefix = f"[{breadcrumb}]\n" if breadcrumb else ""

        while len(para) > size:  # hard-split very long paragraphs
            if current:
                chunks.append(current)
                current = ""
            chunk_content = f"{prefix}{para[:size]}" if prefix and not para.startswith("[") else para[:size]
            chunks.append(chunk_content)
            para = para[size - overlap :]

        content_to_add = f"{prefix}{para}" if (prefix and not para.startswith("[") and not current) else para
        if len(current) + len(content_to_add) + 2 <= size:
            current = f"{current}\n\n{content_to_add}" if current else content_to_add
        else:
            if current:
                chunks.append(current)
            current = content_to_add
    if current:
        chunks.append(current)
    return chunks


def compute_content_hash(content: str) -> str:
    normalized = re.sub(r"\s+", " ", content or "").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _chunk_source_meta(
    chunk_content: str,
    position: int,
    title: str,
    source_type: str,
    source: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "title": title[:300],
        "source_type": source_type,
        "source": source[:1000],
        "position": position,
    }
    if chunk_content.startswith("[") and "]\n" in chunk_content:
        meta["section"] = chunk_content[1 : chunk_content.index("]\n")][:200]
    if extra:
        meta.update(extra)
    return meta


def add_document(
    db: Session,
    chatbot_id: str,
    title: str,
    content: str,
    source_type: str = "text",
    source: str = "",
    *,
    sync_interval_hours: int | None = None,
    meta: dict[str, Any] | None = None,
    deduplicate: bool = True,
    existing_doc: KnowledgeDocument | None = None,
) -> KnowledgeDocument:
    content_hash = compute_content_hash(content)
    now = datetime.now(timezone.utc)

    if deduplicate and existing_doc is None and content_hash:
        duplicate = db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.chatbot_id == chatbot_id,
                KnowledgeDocument.content_hash == content_hash,
            )
        )
        if duplicate:
            dup_meta = dict(duplicate.meta or {})
            dup_meta["duplicate_skipped"] = True
            duplicate.meta = dup_meta
            db.commit()
            return duplicate

    next_sync = now + timedelta(hours=sync_interval_hours) if sync_interval_hours else None
    doc_meta = dict(meta or {})

    if existing_doc is not None:
        if existing_doc.content_hash == content_hash and existing_doc.chunks:
            existing_doc.last_synced_at = now
            existing_doc.next_sync_at = next_sync
            existing_doc.status = "ready"
            db.commit()
            db.refresh(existing_doc)
            return existing_doc
        doc = existing_doc
        doc.title = title[:300]
        doc.content = content
        doc.content_hash = content_hash
        doc.status = "ready"
        doc.sync_interval_hours = sync_interval_hours
        doc.last_synced_at = now
        doc.next_sync_at = next_sync
        doc.meta = doc_meta
        doc.chunks.clear()
        db.flush()
    else:
        doc = KnowledgeDocument(
            chatbot_id=chatbot_id,
            title=title[:300],
            source_type=source_type,
            source=source[:1000],
            content=content,
            content_hash=content_hash,
            status="ready",
            sync_interval_hours=sync_interval_hours,
            last_synced_at=now if source_type == "url" else None,
            next_sync_at=next_sync,
            meta=doc_meta,
        )

    doc.chunks = [
        KnowledgeChunk(
            chatbot_id=chatbot_id,
            position=i,
            content=chunk,
            source_meta=_chunk_source_meta(chunk, i, title, source_type, source, doc_meta),
        )
        for i, chunk in enumerate(chunk_text(content))
    ]
    # On PostgreSQL, compute tsvector for FTS
    if db.get_bind().dialect.name == "postgresql":
        for chunk in doc.chunks:
            chunk.tsv = func.to_tsvector("english", f"{title}\n{chunk.content}")
    embed_chunks(doc.chunks)
    if existing_doc is None:
        db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc



def embed_chunks(chunks: list[KnowledgeChunk], embedder: Embedder | None = None) -> bool:
    """Fill `embedding` on the chunks. On failure the chunks stay keyword-searchable and can be
    embedded later with `python -m scripts.reindex_embeddings`."""
    embedder = embedder or get_embedder()
    if not embedder or not chunks:
        return False
    try:
        vectors = embedder.embed([c.content for c in chunks])
    except Exception:
        logger.exception("Embedding %d chunks with %s failed", len(chunks), embedder.name)
        return False
    for chunk, vector in zip(chunks, vectors):
        chunk.embedding = vector
        chunk.embedding_model = embedder.name
    return True


def chunks_needing_embedding(db: Session, embedder: Embedder, chatbot_id: str | None = None) -> list[KnowledgeChunk]:
    stmt = select(KnowledgeChunk).where(
        or_(KnowledgeChunk.embedding_model.is_(None), KnowledgeChunk.embedding_model != embedder.name)
    )
    if chatbot_id:
        stmt = stmt.where(KnowledgeChunk.chatbot_id == chatbot_id)
    return list(db.scalars(stmt.order_by(KnowledgeChunk.document_id, KnowledgeChunk.position)).all())


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe"}
    BLOCK = {"p", "div", "section", "article", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "main"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(html)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n(\s*\n)+", "\n\n", text)
    return parser.title.strip(), text.strip()


def is_private_ip(ip: str) -> bool:
    """Return True if the IP address is in a private, loopback, link‑local or documentation range."""
    import ipaddress
    try:
        addr = ipaddress.ip_address(ip)
        return addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved
    except ValueError:
        return True  # treat unparsable as unsafe

def resolve_hostname(hostname: str) -> list[str]:
    """Resolve a hostname to a list of IP addresses.
    Returns an empty list on failure.
    """
    import socket
    try:
        return [info[4][0] for info in socket.getaddrinfo(hostname, None)]
    except socket.gaierror:
        return []

def fetch_url(url: str) -> tuple[str, str]:
    """Download a publicly reachable HTTPS page using bounded, SSRF-safe requests."""
    response = safe_request(
        "GET",
        url,
        timeout=15,
        headers={"User-Agent": "GlobalChatbotBot/1.0"},
        follow_get_redirects=True,
    )
    if "html" in response.headers.get("content-type", ""):
        return html_to_text(response.text)
    return "", response.text


class Retriever(Protocol):
    def retrieve(self, db: Session, chatbot_id: str, query: str, k: int = 4) -> list[KnowledgeChunk]: ...


class BM25Retriever:
    k1 = 1.5
    b = 0.75

    def retrieve(self, db: Session, chatbot_id: str, query: str, k: int = 4) -> list[KnowledgeChunk]:
        query_terms = set(tokenize(query))
        if not query_terms:
            return []
        chunks = db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.chatbot_id == chatbot_id)).all()
        if not chunks:
            return []

        docs = [Counter(tokenize(c.content)) for c in chunks]
        lengths = [sum(d.values()) for d in docs]
        avg_len = (sum(lengths) / len(lengths)) or 1
        n = len(docs)
        df = {t: sum(1 for d in docs if t in d) for t in query_terms}

        scored = []
        for chunk, terms, length in zip(chunks, docs, lengths):
            score = 0.0
            for t in query_terms:
                tf = terms.get(t, 0)
                if not tf:
                    continue
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * length / avg_len))
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in scored[:k]]


class PostgresFtsRetriever:
    """PostgreSQL full-text search with tsvector + GIN index. Falls back to BM25 on SQLite."""

    def __init__(self, fallback_retriever: Retriever | None = None):
        self.fallback = fallback_retriever or BM25Retriever()

    def retrieve(self, db: Session, chatbot_id: str, query: str, k: int = 4) -> list[KnowledgeChunk]:
        clean_query = query.strip()
        if not clean_query:
            return []

        # On non-PostgreSQL (e.g. SQLite test database), fall back to BM25
        if db.get_bind().dialect.name != "postgresql":
            return self.fallback.retrieve(db, chatbot_id, clean_query, k)

        try:
            ts_query = func.plainto_tsquery("english", clean_query)
            rank = func.ts_rank_cd(KnowledgeChunk.tsv, ts_query)
            stmt = (
                select(KnowledgeChunk)
                .where(
                    KnowledgeChunk.chatbot_id == chatbot_id,
                    KnowledgeChunk.tsv.op("@@")(ts_query),
                )
                .order_by(rank.desc())
                .limit(k)
            )
            chunks = list(db.scalars(stmt).all())
            if chunks:
                return chunks
        except Exception:
            logger.exception("PostgreSQL FTS query failed for chatbot %s, falling back to BM25", chatbot_id)
            db.rollback()

        return self.fallback.retrieve(db, chatbot_id, clean_query, k)


class VectorRetriever:
    """Nearest chunks by cosine similarity: pgvector HNSW on PostgreSQL, brute force elsewhere."""

    def __init__(self, embedder: Embedder):
        self.embedder = embedder

    def retrieve(self, db: Session, chatbot_id: str, query: str, k: int = 4) -> list[KnowledgeChunk]:
        if not query.strip():
            return []
        try:
            return self._search(db, chatbot_id, self.embedder.embed_one(query), k)
        except Exception:
            logger.exception("Vector search failed for chatbot %s", chatbot_id)
            db.rollback()
            return []

    def _search(self, db: Session, chatbot_id: str, query_vector: list[float], k: int) -> list[KnowledgeChunk]:
        same_bot_and_model = (
            KnowledgeChunk.chatbot_id == chatbot_id,
            KnowledgeChunk.embedding_model == self.embedder.name,
        )
        if db.get_bind().dialect.name == "postgresql":
            # The HNSW index covers every chatbot; iterative scans keep searching until enough rows
            # pass the chatbot filter instead of returning too few (pgvector >= 0.8).
            db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
            distance = KnowledgeChunk.embedding.op("<=>", return_type=Float)(query_vector)
            rows = db.execute(
                select(KnowledgeChunk, distance).where(*same_bot_and_model).order_by(distance).limit(k)
            ).all()
            scored = [(1 - d, chunk) for chunk, d in rows]
        else:
            chunks = db.scalars(select(KnowledgeChunk).where(*same_bot_and_model)).all()
            scored = [(_dot(query_vector, c.embedding), c) for c in chunks if c.embedding]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for score, chunk in scored[:k] if score >= self.embedder.min_similarity]


def _dot(a: list[float], b: list[float]) -> float:
    """Cosine similarity for unit-length vectors (both embedders return normalised vectors)."""
    return sum(x * y for x, y in zip(a, b))


class Reranker(Protocol):
    def rerank(self, query: str, chunks: list[KnowledgeChunk]) -> list[KnowledgeChunk]: ...


class DefaultReranker:
    """Keyword density, exact phrase matching, and document title affinity reranker."""

    def rerank(self, query: str, chunks: list[KnowledgeChunk]) -> list[KnowledgeChunk]:
        if not chunks:
            return []
        query_lower = query.lower()
        terms = set(tokenize(query_lower))
        scored = []
        for rank, chunk in enumerate(chunks):
            # Reciprocal rank prior
            score = 1.0 / (1.0 + rank)
            content_lower = chunk.content.lower()
            # Exact phrase match boost
            if query_lower in content_lower:
                score += 1.5
            # Term overlap boost
            chunk_terms = set(tokenize(content_lower))
            overlap = len(terms.intersection(chunk_terms))
            score += 0.25 * overlap
            scored.append((score, chunk))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in scored]


class NvidiaReranker:
    """Optional NVIDIA NIM reranker; failures are logged and fall back to keyword ranking."""

    def __init__(self):
        self.fallback = DefaultReranker()

    def rerank(self, query: str, chunks: list[KnowledgeChunk]) -> list[KnowledgeChunk]:
        if not chunks:
            return []
        api_key = settings.nvidia_rerank_api_key or settings.nvidia_api_key
        url = (
            f"{settings.nvidia_rerank_base_url.rstrip('/')}/retrieval/nvidia/"
            f"{settings.nvidia_rerank_model.removeprefix('nvidia/')}/reranking"
        )
        try:
            response = safe_request(
                "POST",
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": settings.nvidia_rerank_model,
                    "query": {"text": query},
                    "passages": [{"text": chunk.content} for chunk in chunks],
                    "truncate": "END",
                },
                timeout=15,
                max_bytes=1024 * 1024,
            )
            result = response.json()
            rankings = result.get("rankings") if isinstance(result, dict) else None
            if not isinstance(rankings, list):
                raise ValueError("NVIDIA rerank response did not contain rankings.")
            ranked_indices = []
            for item in rankings:
                if not isinstance(item, dict):
                    raise ValueError("NVIDIA rerank response contained an invalid ranking.")
                index = item.get("index")
                if isinstance(index, int) and 0 <= index < len(chunks) and index not in ranked_indices:
                    ranked_indices.append(index)
            if len(ranked_indices) != len(chunks):
                raise ValueError("NVIDIA rerank response contained incomplete passage rankings.")
            return [chunks[index] for index in ranked_indices]
        except (httpx.HTTPError, UnsafeURLError, ValueError, TypeError, KeyError):
            logger.exception("NVIDIA reranker failed; using keyword reranking")
            return self.fallback.rerank(query, chunks)


class HybridRetriever:
    """Reciprocal rank fusion (RRF) of vector and FTS/BM25 results with reranking hook."""

    rrf_k = 60

    def __init__(self, retrievers: list[Retriever], reranker: Reranker | None = None):
        self.retrievers = retrievers
        self.reranker = reranker or DefaultReranker()

    def retrieve(self, db: Session, chatbot_id: str, query: str, k: int = 4) -> list[KnowledgeChunk]:
        scores: dict[str, float] = {}
        by_id: dict[str, KnowledgeChunk] = {}
        for retriever in self.retrievers:
            for rank, chunk in enumerate(retriever.retrieve(db, chatbot_id, query, k=k * 3)):
                scores[chunk.id] = scores.get(chunk.id, 0.0) + 1 / (self.rrf_k + rank + 1)
                by_id[chunk.id] = chunk

        ranked = sorted(scores, key=scores.get, reverse=True)
        initial_candidates = [by_id[chunk_id] for chunk_id in ranked[: k * 2]]
        reranked = self.reranker.rerank(query, initial_candidates)
        return reranked[:k]


def get_retriever() -> Retriever:
    mode = settings.retrieval_mode
    fts = PostgresFtsRetriever(fallback_retriever=BM25Retriever())
    embedder = get_embedder() if mode not in ("bm25", "fts") else None
    if mode == "bm25" or not embedder:
        return BM25Retriever()
    if mode == "fts":
        return fts
    if mode == "vector":
        return VectorRetriever(embedder)
    if settings.reranker_provider == "nvidia":
        if not (settings.nvidia_rerank_api_key or settings.nvidia_api_key):
            raise RuntimeError("RERANKER_PROVIDER=nvidia requires NVIDIA_RERANK_API_KEY or NVIDIA_API_KEY.")
        reranker = NvidiaReranker()
    elif settings.reranker_provider == "keyword":
        reranker = DefaultReranker()
    else:
        raise ValueError(f"Unsupported RERANKER_PROVIDER: {settings.reranker_provider}")
    return HybridRetriever([VectorRetriever(embedder), fts], reranker=reranker)
