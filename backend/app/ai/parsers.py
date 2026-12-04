"""Document parsing (TXT/MD/CSV/JSON/HTML/PDF/DOCX) with malware-safe checks and NVIDIA Nemotron Parse fallback."""

import base64
import io
import logging
import zipfile
from typing import Any

import docx
import pypdf

from app.core.config import settings
from app.core.safe_http import safe_request

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = (".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm", ".pdf", ".docx")
MAX_DOCX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024

_DANGEROUS_PREFIXES = (
    b"MZ",              # Windows PE/EXE/DLL
    b"\x7fELF",         # Linux ELF binary
    b"\xca\xfe\xba\xbe",  # Mach-O universal / Java class
    b"\xfe\xed\xfa\xce",  # Mach-O 32-bit
    b"\xfe\xed\xfa\xcf",  # Mach-O 64-bit
    b"\xcf\xfa\xed\xfe",  # Mach-O little-endian
)


class FileValidationError(ValueError):
    pass


def validate_upload_file(filename: str, raw: bytes) -> str:
    """Validate extension, size, magic bytes, and zip-bomb / binary signatures. Returns normalized extension."""
    name = (filename or "upload.txt").strip()
    lower = name.lower()
    ext = ""
    for candidate in ALLOWED_EXTENSIONS:
        if lower.endswith(candidate):
            ext = candidate
            break
    if not ext:
        raise FileValidationError(f"Supported file types: {', '.join(ALLOWED_EXTENSIONS)}")

    if not raw:
        raise FileValidationError("File is empty")

    if len(raw) > settings.knowledge_max_upload_bytes:
        raise FileValidationError("File exceeds maximum allowed size")

    for sig in _DANGEROUS_PREFIXES:
        if raw.startswith(sig):
            raise FileValidationError("Executable or binary files are not allowed")

    if ext == ".pdf":
        if not raw.lstrip()[:5].startswith(b"%PDF-"):
            raise FileValidationError("Invalid PDF file signature")
    elif ext == ".docx":
        if not raw.startswith(b"PK\x03\x04"):
            raise FileValidationError("Invalid DOCX archive signature")
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                infos = zf.infolist()
                total_uncompressed = sum(i.file_size for i in infos)
                if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise FileValidationError("DOCX archive exceeds uncompressed size safety limit")
                names = {i.filename for i in infos}
                if "word/document.xml" not in names:
                    raise FileValidationError("Invalid DOCX structure (missing word/document.xml)")
        except zipfile.BadZipFile as exc:
            raise FileValidationError("Corrupted DOCX archive") from exc
    else:
        if b"\x00" in raw:
            raise FileValidationError("Binary content is not allowed in text files")

    return ext


def _parse_scanned_pdf_with_nvidia(raw: bytes) -> str:
    """Fallback to NVIDIA Nemotron Parse for scanned PDFs when NVIDIA_API_KEY is configured."""
    if not settings.nvidia_api_key:
        return ""
    base_url = (settings.nvidia_base_url or "https://integrate.api.nvidia.com/v1").rstrip("/")
    b64 = base64.b64encode(raw).decode("ascii")
    try:
        response = safe_request(
            "POST",
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {settings.nvidia_api_key}"},
            json={
                "model": settings.nvidia_parse_model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Extract all readable text and headings in markdown."},
                            {"type": "image_url", "image_url": {"url": f"data:application/pdf;base64,{b64}"}},
                        ],
                    }
                ],
                "max_tokens": 4096,
            },
            timeout=30,
        )
        data = response.json()
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            return (msg.get("content") or "").strip()
    except Exception as exc:
        logger.warning("NVIDIA Nemotron Parse fallback failed (%s); using pypdf output", type(exc).__name__)
    return ""


def extract_pdf_text(raw: bytes) -> tuple[str, dict[str, Any]]:
    reader = pypdf.PdfReader(io.BytesIO(raw))
    page_texts: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            page_texts.append(f"## Page {idx}\n\n{txt}")
    combined = "\n\n".join(page_texts).strip()
    meta: dict[str, Any] = {"parser": "pypdf", "pages": len(reader.pages), "ocr_used": False}

    # If scanned PDF yields almost no text and NVIDIA_API_KEY is available, try Nemotron Parse
    if len(combined) < 30 and settings.nvidia_api_key:
        parsed = _parse_scanned_pdf_with_nvidia(raw)
        if parsed:
            combined = parsed
            meta["parser"] = "nvidia_nemotron_parse"
            meta["ocr_used"] = True
    return combined, meta


def extract_docx_text(raw: bytes) -> tuple[str, dict[str, Any]]:
    document = docx.Document(io.BytesIO(raw))
    lines: list[str] = []
    for para in document.paragraphs:
        txt = (para.text or "").strip()
        if not txt:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading 1"):
            lines.append(f"# {txt}")
        elif style_name.startswith("heading 2"):
            lines.append(f"## {txt}")
        elif style_name.startswith("heading"):
            lines.append(f"### {txt}")
        else:
            lines.append(txt)

    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" | ".join(cells))

    return "\n\n".join(lines).strip(), {"parser": "python-docx", "paragraphs": len(document.paragraphs)}


def extract_document_text(filename: str, raw: bytes) -> tuple[str, dict[str, Any]]:
    """Validate and extract readable text + metadata from supported file formats."""
    from app.ai.knowledge import html_to_text

    ext = validate_upload_file(filename, raw)
    if ext == ".pdf":
        return extract_pdf_text(raw)
    if ext == ".docx":
        return extract_docx_text(raw)
    text = raw.decode("utf-8", errors="ignore")
    if ext in (".html", ".htm"):
        title, clean = html_to_text(text)
        return clean, {"parser": "html", "html_title": title}
    return text.strip(), {"parser": "text"}
