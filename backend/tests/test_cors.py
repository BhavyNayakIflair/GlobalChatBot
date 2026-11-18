import asyncio

from starlette.requests import Request

from app.core.config import settings
from app.core.cors import RouteAwareCORSMiddleware
from app.api.routes.public import _client_ip


def _request(peer, headers=()):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/public/chat",
            "headers": [(name.lower().encode(), value.encode()) for name, value in headers],
            "client": (peer, 12345),
            "server": ("api.example", 8000),
            "scheme": "http",
            "query_string": b"",
            "http_version": "1.1",
        }
    )


def test_forwarded_for_ignored_for_untrusted_peer(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_ips", ["10.0.0.0/8"])

    assert _client_ip(_request("198.51.100.10", [("X-Forwarded-For", "203.0.113.2")])) == "198.51.100.10"


def test_forwarded_for_uses_first_untrusted_hop(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_ips", ["10.0.0.0/8"])
    request = _request(
        "10.0.0.2",
        [("X-Forwarded-For", "203.0.113.2, 10.0.0.1")],
    )

    assert _client_ip(request) == "203.0.113.2"


def test_widget_cors_is_open_but_admin_cors_is_restricted():
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    middleware = RouteAwareCORSMiddleware(app, admin_origins=["https://admin.example"], development=False)

    async def run(path, origin=None):
        messages = []

        async def send(message):
            messages.append(message)

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": [(b"origin", origin.encode())] if origin else [],
        }
        await middleware(scope, receive, send)
        return messages[0]

    widget = asyncio.run(run("/api/public/chatbots/key/config", "https://customer.example"))
    admin = asyncio.run(run("/api/chatbots", "https://evil.example"))
    allowed_admin = asyncio.run(run("/api/chatbots", "https://admin.example"))
    widget_asset = asyncio.run(run("/widget/chatbot-widget.js"))

    widget_headers = dict(widget["headers"])
    admin_headers = dict(admin["headers"])
    allowed_headers = dict(allowed_admin["headers"])
    widget_asset_headers = dict(widget_asset["headers"])
    assert widget_headers[b"access-control-allow-origin"] == b"*"
    assert b"access-control-allow-origin" not in admin_headers
    assert allowed_headers[b"access-control-allow-origin"] == b"https://admin.example"
    assert widget_asset_headers[b"cache-control"] == b"no-cache, must-revalidate"
