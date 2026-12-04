import io
import zipfile
from datetime import datetime, timedelta, timezone

import docx
import httpx
import pytest

from app.ai import crawler, parsers
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.jobs import process_job
from app.models import Job, KnowledgeChunk, KnowledgeDocument
from app.worker import sweep_due_knowledge_syncs


def _minimal_pdf(text: str) -> bytes:
    """Build a valid single-page PDF containing `text` without external dependencies."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin1"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin1"))
    return bytes(out)


def _sample_docx() -> bytes:
    doc = docx.Document()
    doc.add_heading("Refund Policy", level=1)
    doc.add_paragraph("Customers can request a full refund within 30 days of purchase.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Plan"
    table.cell(0, 1).text = "Warranty"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_pdf_docx_parsing_malware_checks_and_nemotron_fallback(client, auth, chatbot, monkeypatch):
    # 1. Valid PDF upload via background job endpoint
    pdf_bytes = _minimal_pdf("Acme PDF Warranty is 24 months")
    res = client.post(
        f"/api/chatbots/{chatbot['id']}/jobs/upload",
        files={"file": ("warranty.pdf", pdf_bytes, "application/pdf")},
        headers=auth,
    )
    assert res.status_code == 202
    assert process_job(res.json()["id"]) is True

    with SessionLocal() as db:
        doc = db.query(KnowledgeDocument).filter_by(chatbot_id=chatbot["id"]).one()
        assert "Warranty is 24 months" in doc.content
        assert doc.chunks[0].source_meta["source"] == "warranty.pdf"

    # 2. Valid DOCX upload (synchronous /file endpoint also supports DOCX)
    docx_bytes = _sample_docx()
    res2 = client.post(
        f"/api/chatbots/{chatbot['id']}/knowledge/file",
        files={"file": ("policy.docx", docx_bytes)},
        headers=auth,
    )
    assert res2.status_code == 201
    assert res2.json()["chunk_count"] >= 1

    # 3. Duplicate content-hash detection (same DOCX uploaded again reuses existing document)
    res_dup = client.post(
        f"/api/chatbots/{chatbot['id']}/knowledge/file",
        files={"file": ("policy-copy.docx", docx_bytes)},
        headers=auth,
    )
    assert res_dup.status_code == 201
    assert res_dup.json()["id"] == res2.json()["id"]

    # 4. Malware-safe rejection: PE executable disguised as PDF, and fake DOCX missing document.xml
    bad_exe = client.post(
        f"/api/chatbots/{chatbot['id']}/jobs/upload",
        files={"file": ("evil.pdf", b"MZ\x90\x00fake-exe")},
        headers=auth,
    )
    assert bad_exe.status_code == 400

    bad_zip_buf = io.BytesIO()
    with zipfile.ZipFile(bad_zip_buf, "w") as zf:
        zf.writestr("random.txt", "hello")
    bad_docx = client.post(
        f"/api/chatbots/{chatbot['id']}/jobs/upload",
        files={"file": ("bad.docx", bad_zip_buf.getvalue())},
        headers=auth,
    )
    assert bad_docx.status_code == 400

    # 5. Scanned PDF triggers NVIDIA Nemotron Parse fallback when NVIDIA_API_KEY is set
    scanned_pdf = _minimal_pdf("")
    monkeypatch.setattr(settings, "nvidia_api_key", "nvapi-test")
    monkeypatch.setattr(
        parsers,
        "safe_request",
        lambda *_a, **_kw: httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Extracted OCR invoice text"}}]},
            request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
        ),
    )
    text, meta = parsers.extract_pdf_text(scanned_pdf)
    assert "Extracted OCR invoice text" in text
    assert meta["ocr_used"] is True


def test_crawler_sitemap_robots_same_domain_and_resync_schedule(client, auth, chatbot, monkeypatch):
    pages = {
        "https://docs.example.com/robots.txt": (
            200,
            "text/plain",
            "User-agent: *\nDisallow: /private\nSitemap: https://docs.example.com/sitemap.xml\n",
        ),
        "https://docs.example.com/sitemap.xml": (
            200,
            "application/xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://docs.example.com/guide</loc></url>
              <url><loc>https://docs.example.com/private/secret</loc></url>
              <url><loc>https://otherdomain.com/external</loc></url>
            </urlset>""",
        ),
        "https://docs.example.com/": (
            200,
            "text/html",
            "<html><title>Home</title><body><p>Welcome home.</p>"
            "<a href='/faq'>FAQ</a><a href='https://evil.example/phish'>External</a></body></html>",
        ),
        "https://docs.example.com/guide": (
            200,
            "text/html",
            "<html><title>Guide</title><body><p>Setup guide content.</p></body></html>",
        ),
        "https://docs.example.com/faq": (
            200,
            "text/html",
            "<html><title>FAQ</title><body><p>Frequently asked questions.</p></body></html>",
        ),
        "https://docs.example.com/private/secret": (
            200,
            "text/html",
            "<html><title>Secret</title><body><p>Should not be crawled.</p></body></html>",
        ),
    }

    fetched_urls = []

    def fake_safe_request(method, url, **_kwargs):
        fetched_urls.append(url)
        if url not in pages:
            return httpx.Response(404, text="", request=httpx.Request(method, url))
        code, ctype, body = pages[url]
        return httpx.Response(code, headers={"content-type": ctype}, text=body, request=httpx.Request(method, url))

    monkeypatch.setattr(crawler, "safe_request", fake_safe_request)
    from app.ai import knowledge
    monkeypatch.setattr(knowledge, "safe_request", fake_safe_request)

    crawl_job = client.post(
        f"/api/chatbots/{chatbot['id']}/jobs/crawl",
        json={
            "url": "https://docs.example.com/",
            "crawl_site": True,
            "max_pages": 10,
            "max_depth": 2,
            "sync_interval_hours": 24,
        },
        headers=auth,
    )
    assert crawl_job.status_code == 202
    assert process_job(crawl_job.json()["id"]) is True

    # Verify same-domain & robots.txt respected
    assert "https://otherdomain.com/external" not in fetched_urls
    assert "https://evil.example/phish" not in fetched_urls
    assert "https://docs.example.com/private/secret" not in fetched_urls

    docs = client.get(f"/api/chatbots/{chatbot['id']}/knowledge", headers=auth).json()
    titles = {d["title"] for d in docs}
    assert titles == {"Home", "Guide", "FAQ"}

    # Trigger scheduled re-sync sweeper when next_sync_at is due
    home_doc = next(d for d in docs if d["title"] == "Home")
    with SessionLocal() as db:
        row = db.get(KnowledgeDocument, home_doc["id"])
        row.next_sync_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()

    enqueued = sweep_due_knowledge_syncs()
    assert enqueued >= 1
