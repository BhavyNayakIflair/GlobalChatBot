import html
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.ai.providers import resolve_provider_name
from app.api import api_router
from app.core.config import settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")

WIDGET_DIST = Path(__file__).resolve().parents[2] / "frontend" / "widget" / "dist"

app = FastAPI(title=settings.app_name, version="1.0.0")

# The widget runs on arbitrary customer domains, so CORS is open; per-chatbot domain allow-lists
# are enforced in the public routes. Admin endpoints use bearer tokens, not cookies.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

if WIDGET_DIST.is_dir():
    app.mount("/widget", StaticFiles(directory=WIDGET_DIST), name="widget")
else:
    logger.warning("Widget bundle not found at %s. Run `npm run build` in frontend/widget.", WIDGET_DIST)

# After logging LLM provider
# After logging LLM provider
logger.info("LLM provider: %s (model %s)", resolve_provider_name(None), settings.default_llm_model)

# Validate production settings (will raise if insecure defaults are used)
settings.validate_production_settings()

# Apply admin‑only CORS if origins are configured
if settings.admin_cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.admin_cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["*"],
        allow_credentials=True,
    )


# Validate production settings (will raise if insecure defaults are used)
settings.validate_production_settings()



@app.get("/")
def root():
    return {"message": f"{settings.app_name} API", "status": "running", "docs": "/docs"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/demo/{public_key}", response_class=HTMLResponse, include_in_schema=False)
def demo_page(public_key: str):
    """A stand-in 'customer website' to try the embed snippet end to end."""
    base = settings.public_base_url.rstrip("/")
    key = html.escape(public_key)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Widget demo</title>
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:60px auto;padding:0 20px;color:#1f2937;line-height:1.6}}
code{{background:#f3f4f6;padding:2px 6px;border-radius:4px}}</style></head>
<body><h1>Demo customer website</h1>
<p>This page simulates a live website. The chat bubble in the corner is loaded by one script tag:</p>
<pre><code>&lt;script src="{base}/widget/chatbot-widget.js" data-bot-key="{key}" data-api-url="{base}" defer&gt;&lt;/script&gt;</code></pre>
<script src="{base}/widget/chatbot-widget.js" data-bot-key="{key}" data-api-url="{base}" defer></script>
</body></html>"""
