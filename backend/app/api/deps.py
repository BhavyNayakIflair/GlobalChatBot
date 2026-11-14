from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db, get_async_db
from app.core.security import decode_access_token
from app.models import Chatbot, User

bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]
AsyncDB = Annotated["AsyncSession", Depends(get_async_db)]  # type: ignore


def get_current_user(db: DB, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    user_id = decode_access_token(credentials.credentials) if credentials else None
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_owned_chatbot(chatbot_id: str, db: DB, user: CurrentUser) -> Chatbot:
    """Load a chatbot and enforce that it belongs to the caller's tenant."""
    chatbot = db.get(Chatbot, chatbot_id)
    if not chatbot or chatbot.tenant_id != user.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chatbot not found")
    return chatbot


OwnedChatbot = Annotated[Chatbot, Depends(get_owned_chatbot)]

bearer = HTTPBearer(auto_error=False)

DB = Annotated[Session, Depends(get_db)]


def get_current_user(db: DB, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    user_id = decode_access_token(credentials.credentials) if credentials else None
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_owned_chatbot(chatbot_id: str, db: DB, user: CurrentUser) -> Chatbot:
    """Load a chatbot and enforce that it belongs to the caller's tenant."""
    chatbot = db.get(Chatbot, chatbot_id)
    if not chatbot or chatbot.tenant_id != user.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chatbot not found")
    return chatbot


OwnedChatbot = Annotated[Chatbot, Depends(get_owned_chatbot)]
