"""Structured JSON logging, request ID correlation, Sentry PII-safe init, and Prometheus metrics."""

import contextvars
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response

from app.ai.safety import redact_pii
from app.core.config import settings

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")

_SAFE_REQ_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")

# Prometheus metrics
HTTP_REQUESTS = Counter("gcb_http_requests_total", "Total HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram("gcb_http_request_duration_seconds", "HTTP request latency in seconds", ["method", "route"])
LLM_LATENCY = Histogram("gcb_llm_request_duration_seconds", "LLM reply latency in seconds", ["provider", "model"])
LLM_TOKENS = Counter("gcb_llm_tokens_total", "LLM tokens processed", ["provider", "model", "kind"])
LLM_ERRORS = Counter("gcb_llm_errors_total", "LLM provider errors", ["provider", "error_type"])
JOB_QUEUE_DEPTH = Gauge("gcb_job_queue_depth", "Pending jobs in Redis/DB queue")
JOB_EXECUTIONS = Counter("gcb_job_executions_total", "Background job outcomes", ["job_type", "status"])
INTEGRATION_DELIVERIES = Counter(
    "gcb_integration_deliveries_total", "Integration delivery outcomes", ["integration_type", "status"]
)


def get_request_id() -> str:
    return request_id_ctx.get() or ""


def sanitize_request_id(raw: str | None) -> str:
    if raw and _SAFE_REQ_ID_RE.match(raw.strip()):
        return raw.strip()
    return uuid.uuid4().hex


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", None) or get_request_id() or "-",
            "message": redact_pii(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_pii(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    fmt_mode = (settings.log_format or "").strip().lower()
    use_json = fmt_mode == "json" or (not fmt_mode and settings.app_env != "development")
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.INFO)
    req_filter = RequestIdFilter()
    for handler in root.handlers:
        handler.addFilter(req_filter)
        if use_json:
            handler.setFormatter(JsonLogFormatter())
        else:
            handler.setFormatter(logging.Formatter("%(levelname)s [%(request_id)s] %(name)s: %(message)s"))


def scrub_sentry_event(event: dict[str, Any], _hint: dict[str, Any] | None = None) -> dict[str, Any]:
    req = event.get("request")
    if isinstance(req, dict):
        headers = req.get("headers")
        if isinstance(headers, dict):
            for sensitive in ("authorization", "cookie", "x-csrf-token", "x-widget-token", "x-webhook-secret"):
                for k in list(headers.keys()):
                    if k.lower() == sensitive:
                        headers[k] = "[Filtered]"
        req.pop("cookies", None)
    if "user" in event and isinstance(event["user"], dict):
        event["user"].pop("email", None)
        event["user"].pop("ip_address", None)
    return event


def init_sentry() -> bool:
    dsn = (settings.sentry_dsn or "").strip()
    if not dsn:
        return False
    import sentry_sdk

    sentry_sdk.init(
        dsn=dsn,
        environment=settings.app_env,
        send_default_pii=False,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        before_send=scrub_sentry_event,
    )
    return True


def render_prometheus_metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


class RequestObservabilityMiddleware:
    """ASGI middleware that correlates X-Request-ID and records Prometheus HTTP metrics without buffering SSE."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        req_id = sanitize_request_id(headers.get("x-request-id"))
        token = request_id_ctx.set(req_id)
        started = time.monotonic()
        method = scope.get("method", "GET")
        status_code = "500"

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = str(message.get("status", 200))
                resp_headers = MutableHeaders(scope=message)
                resp_headers["X-Request-ID"] = req_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration = time.monotonic() - started
            route_obj = scope.get("route")
            route_path = getattr(route_obj, "path", None) or scope.get("path", "/")
            HTTP_REQUESTS.labels(method=method, route=route_path, status=status_code).inc()
            HTTP_LATENCY.labels(method=method, route=route_path).observe(duration)
            request_id_ctx.reset(token)
