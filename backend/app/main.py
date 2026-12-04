import html
import logging
import secrets
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text

from app.ai.providers import resolve_provider_name
from app.api import api_router
from app.core.config import settings
from app.core.cors import RouteAwareCORSMiddleware
from app.core.database import SessionLocal
from app.core.jobs import get_worker_heartbeat, refresh_queue_depth_metric
from app.core.observability import (
    RequestObservabilityMiddleware,
    configure_logging,
    init_sentry,
    render_prometheus_metrics,
)
from app.core.redis_client import _resolved_redis_url, get_redis
from app.core.widget_assets import widget_script_url
from app.services.usage import PoliteLimitError

configure_logging()
init_sentry()
logger = logging.getLogger("app")

WIDGET_DIST = Path(__file__).resolve().parents[2] / "frontend" / "widget" / "dist"
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"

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
app.add_middleware(RequestObservabilityMiddleware)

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


def _expected_alembic_heads() -> set[str]:
    if not ALEMBIC_INI.exists():
        return set()
    cfg = Config(str(ALEMBIC_INI))
    script = ScriptDirectory.from_config(cfg)
    return set(script.get_heads())


@app.get("/")
def root():
    return {"message": f"{settings.app_name} API", "status": "running", "docs": "/docs"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/healthz")
def healthz():
    """Lightweight liveness probe."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    """Readiness probe checking database, Alembic migrations, and Redis (when configured)."""
    checks: dict[str, str] = {}
    ready = True

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
            bind = db.get_bind()
            tables = set(inspect(bind).get_table_names())
            if "alembic_version" in tables:
                rows = db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
                current = {r[0] for r in rows}
                heads = _expected_alembic_heads()
                if heads and not (current & heads):
                    checks["migrations"] = f"outdated ({','.join(current) or 'none'})"
                    ready = False
                else:
                    checks["migrations"] = "ok"
            elif "tenants" in tables:
                checks["migrations"] = "schema_ok"
            else:
                checks["migrations"] = "missing_tables"
                ready = False
    except Exception as exc:
        checks["database"] = f"error: {type(exc).__name__}"
        checks["migrations"] = "unknown"
        ready = False

    if _resolved_redis_url():
        try:
            get_redis().ping()
            checks["redis"] = "ok"
        except Exception as exc:
            checks["redis"] = f"error: {type(exc).__name__}"
            ready = False
    else:
        checks["redis"] = "disabled"

    code = status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=code, content={"status": "ready" if ready else "not_ready", "checks": checks})


@app.get("/api/status")
def system_status():
    """Uptime-friendly status summary for monitors."""
    worker = get_worker_heartbeat()
    return {"status": "ok", "worker": worker}


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    if settings.metrics_token:
        auth_header = request.headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(token, settings.metrics_token):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid metrics token")
    try:
        with SessionLocal() as db:
            refresh_queue_depth_metric(db)
    except Exception:
        pass
    return render_prometheus_metrics()


@app.get("/demo/{public_key}", response_class=HTMLResponse, include_in_schema=False)
def demo_page(public_key: str):
    """A stand-in 'customer website' to try the embed snippet end to end."""
    base = settings.public_base_url.rstrip("/")
    script_url = widget_script_url(base)
    key = html.escape(public_key)
    return HTMLResponse(
        content=f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Widget demo</title>
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:60px auto;padding:0 20px;color:#1f2937;line-height:1.6}}
code{{background:#f3f4f6;padding:2px 6px;border-radius:4px}}</style></head>
<body><h1>Demo customer website</h1>
<p>This page simulates a live website. The chat bubble in the corner is loaded by one script tag:</p>
<pre><code>&lt;script src="{script_url}" data-bot-key="{key}" data-api-url="{base}" defer&gt;&lt;/script&gt;</code></pre>
<script src="{script_url}" data-bot-key="{key}" data-api-url="{base}" defer></script>
</body></html>""",
        headers={"Cache-Control": "no-store"},
    )
