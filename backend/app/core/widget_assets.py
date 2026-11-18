from hashlib import sha256
from pathlib import Path


WIDGET_BUNDLE = Path(__file__).resolve().parents[3] / "frontend" / "widget" / "dist" / "chatbot-widget.js"


def widget_script_url(base_url: str) -> str:
    """Return a content-versioned URL so browsers fetch rebuilt widget code."""
    bundle_url = f"{base_url.rstrip('/')}/widget/chatbot-widget.js"
    try:
        version = sha256(WIDGET_BUNDLE.read_bytes()).hexdigest()[:12]
    except OSError:
        return bundle_url
    return f"{bundle_url}?v={version}"
