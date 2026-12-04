"""Path-aware CORS: public widget routes are embeddable; admin routes are origin restricted."""

from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import Response


class RouteAwareCORSMiddleware:
    def __init__(self, app, *, admin_origins: list[str], development: bool):
        self.app = app
        self.admin_origins = set(admin_origins)
        self.development = development

    @staticmethod
    def _is_widget_path(path: str) -> bool:
        return path.startswith(("/api/public/", "/widget/", "/demo/"))

    def _allowed_admin_origin(self, origin: str) -> bool:
        if origin in self.admin_origins:
            return True
        if not self.development:
            return False
        try:
            return urlsplit(origin).hostname in {
                "localhost",
                "127.0.0.1",
                "::1",
            }
        except ValueError:
            return False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        origin = headers.get("origin")
        widget = self._is_widget_path(scope.get("path", ""))
        widget_asset = scope.get("path", "").startswith("/widget/")
        if not origin and not widget_asset:
            await self.app(scope, receive, send)
            return

        allowed = widget or (origin is not None and self._allowed_admin_origin(origin))
        is_preflight = scope["method"] == "OPTIONS" and headers.get("access-control-request-method")
        if is_preflight and not allowed:
            await Response(status_code=400)(scope, receive, send)
            return

        if is_preflight:
            allow_origin = "*" if widget else origin
            response_headers = {
                "Access-Control-Allow-Origin": allow_origin,
                "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
                "Access-Control-Allow-Headers": headers.get(
                    "access-control-request-headers",
                    "Authorization, Content-Type, X-CSRF-Token, X-Widget-Token",
                ),
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            }
            if not widget:
                response_headers["Access-Control-Allow-Credentials"] = "true"
            await Response(status_code=200, headers=response_headers)(scope, receive, send)
            return

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                if widget_asset:
                    qs = scope.get("query_string", b"")
                    if b"v=" in qs:
                        response_headers["Cache-Control"] = "public, max-age=31536000, immutable"
                    else:
                        response_headers["Cache-Control"] = "no-cache, must-revalidate"
                if allowed and origin:
                    response_headers["Access-Control-Allow-Origin"] = "*" if widget else origin
                    if not widget:
                        response_headers["Access-Control-Allow-Credentials"] = "true"
                    response_headers.add_vary_header("Origin")
            await send(message)

        await self.app(scope, receive, send_with_cors)
