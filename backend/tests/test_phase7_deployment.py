import asyncio

import pytest
from cryptography.fernet import Fernet

from app.core.config import Settings
from app.core.cors import RouteAwareCORSMiddleware


def test_production_startup_validation_rejects_insecure_and_accepts_valid():
    bad = Settings(
        app_env="production",
        debug=True,
        secret_key="replace_with_a_secure_random_secret",
        database_url="postgresql+psycopg://u:change_me@db:5432/db",
        integration_encryption_key="",
        public_base_url="http://localhost:8000",
        frontend_url="http://localhost:5173",
        admin_cors_origins=[],
        trusted_proxy_ips=[],
    )
    with pytest.raises(RuntimeError) as exc_info:
        bad.validate_production_settings()
    msg = str(exc_info.value)
    assert "debug=True" in msg
    assert "secret_key" in msg
    assert "default DB credentials" in msg
    assert "INTEGRATION_ENCRYPTION_KEY" in msg
    assert "PUBLIC_BASE_URL" in msg
    assert "FRONTEND_URL" in msg
    assert "ADMIN_CORS_ORIGINS" in msg
    assert "TRUSTED_PROXY_IPS" in msg

    good = Settings(
        app_env="production",
        debug=False,
        secret_key="a" * 48,
        database_url="postgresql+psycopg://u:sUpErStr0ngPass!@postgres:5432/chatbot_db",
        integration_encryption_key=Fernet.generate_key().decode(),
        public_base_url="https://api.acme.example",
        frontend_url="https://admin.acme.example",
        admin_cors_origins=["https://admin.acme.example"],
        trusted_proxy_ips=["172.16.0.0/12"],
    )
    good.validate_production_settings()


def test_widget_asset_long_cache_when_versioned():
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    middleware = RouteAwareCORSMiddleware(app, admin_origins=["https://admin.example"], development=False)

    async def run(qs: bytes):
        messages = []

        async def send(msg):
            messages.append(msg)

        await middleware(
            {"type": "http", "method": "GET", "path": "/widget/chatbot-widget.js", "query_string": qs, "headers": []},
            lambda: None,
            send,
        )
        return dict(messages[0]["headers"])

    unversioned = asyncio.run(run(b""))
    versioned = asyncio.run(run(b"v=abc123def456"))
    assert unversioned[b"cache-control"] == b"no-cache, must-revalidate"
    assert versioned[b"cache-control"] == b"public, max-age=31536000, immutable"
