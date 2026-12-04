import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_async_db, get_db
from app.core.security import decode_access_token_payload
from app.models import Chatbot, User

ACCESS_COOKIE_NAME = "gcb_access_token"
REFRESH_COOKIE_NAME = "gcb_refresh_token"
CSRF_COOKIE_NAME = "gcb_csrf_token"
CSRF_HEADER_NAME = "x-csrf-token"

bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]
AsyncDB = Annotated["AsyncSession", Depends(get_async_db)]  # type: ignore


def _verify_csrf(request: Request) -> None:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME) or ""
    header_csrf = request.headers.get(CSRF_HEADER_NAME) or ""
    if not cookie_csrf or not header_csrf or not secrets.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF token missing or invalid")


def get_current_user(
    request: Request,
    db: DB,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> User:
    token: str | None = None
    via_cookie = False
    if credentials and credentials.credentials:
        token = credentials.credentials
    elif request.cookies.get(ACCESS_COOKIE_NAME):
        token = request.cookies.get(ACCESS_COOKIE_NAME)
        via_cookie = True

    payload = decode_access_token_payload(token) if token else None
    user_id = payload.get("sub") if payload else None
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload and payload.get("tv", 0) != user.token_version:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Session has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if via_cookie:
        _verify_csrf(request)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_role(*allowed_roles: str):
    """Enforce that the authenticated user holds one of the allowed workspace roles."""

    def _checker(user: CurrentUser) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Insufficient permissions (requires role: {', '.join(allowed_roles)})",
            )
        return user

    return _checker


def get_owned_chatbot(chatbot_id: str, db: DB, user: CurrentUser) -> Chatbot:
    """Load a chatbot and enforce that it belongs to the caller's tenant."""
    chatbot = db.get(Chatbot, chatbot_id)
    if not chatbot or chatbot.tenant_id != user.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chatbot not found")
    return chatbot


OwnedChatbot = Annotated[Chatbot, Depends(get_owned_chatbot)]
