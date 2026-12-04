import html
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.ai.providers import resolve_provider_name
from app.api import api_router
from app.core.config import settings
from app.core.cors import RouteAwareCORSMiddleware
from app.core.widget_assets import widget_script_url
from app.services.usage import PoliteLimitError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")

WIDGET_DIST = Path(__file__).resolve().parents[2] / "frontend" / "widget" / "dist"

app = FastAPI(title=settings.app_name, version="1.0.0")


@app.exception_handler(PoliteLimitError)
async def polite_limit_handler(_request: Request, exc: PoliteLimitError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.code},
    )

app.include_router(api_router)
app.add_middleware(
    RouteAwareCORSMiddleware,
    admin_origins=[*settings.admin_cors_origins, settings.frontend_url],
    development=settings.app_env == "development",
)

if WIDGET_DIST.is_dir():
    app.mount("/widget", StaticFiles(directory=WIDGET_DIST), name="widget")
else:
    logger.warning("Widget bundle not found at %s. Run `npm run build` in frontend/widget.", WIDGET_DIST)

logger.info("LLM provider: %s (model %s)", resolve_provider_name(None), settings.default_llm_model)

# Validate production settings (will raise if insecure defaults are used)
settings.validate_production_settings()

# Optionally seed the first owner when BOOTSTRAP_OWNER_EMAIL + BOOTSTRAP_OWNER_PASSWORD are set
try:
    from scripts.bootstrap_owner import ensure_bootstrap_owner
    ensure_bootstrap_owner()
except Exception:
    pass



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
    script_url = widget_script_url(base)
    key = html.escape(public_key)
    return HTMLResponse(content=f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Widget demo</title>
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:60px auto;padding:0 20px;color:#1f2937;line-height:1.6}}
code{{background:#f3f4f6;padding:2px 6px;border-radius:4px}}</style></head>
<body><h1>Demo customer website</h1>
<p>This page simulates a live website. The chat bubble in the corner is loaded by one script tag:</p>
<pre><code>&lt;script src="{script_url}" data-bot-key="{key}" data-api-url="{base}" defer&gt;&lt;/script&gt;</code></pre>
<script src="{script_url}" data-bot-key="{key}" data-api-url="{base}" defer></script>
</body></html>""", headers={"Cache-Control": "no-store"})
