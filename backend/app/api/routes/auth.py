import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DB
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Tenant, User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut

# Simple in‑memory login throttling store: {key -> [timestamps]}
# key is "ip" or "email" (we track per‑email)
_login_attempts: defaultdict[str, list[float]] = defaultdict(list)


def _throttle_allowed(key: str) -> bool:
    """Return True if the number of recent attempts is below the limit.
    Cleans up timestamps older than the configured window.
    """
    now = time.time()
    attempts = _login_attempts[key]
    window = settings.login_attempt_window
    attempts = [t for t in attempts if now - t < window]
    _login_attempts[key] = attempts
    return len(attempts) < settings.login_attempts_limit


def _record_attempt(key: str) -> None:
    _login_attempts[key].append(time.time())


router = APIRouter(prefix="/auth", tags=["auth"])



@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: DB):
    """Create a new tenant (company) and its owner account."""
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    tenant = Tenant(name=body.company_name)
    user = User(tenant=tenant, email=email, full_name=body.full_name, hashed_password=hash_password(body.password))
    db.add_all([tenant, user])
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: DB):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not user.is_active or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    out = UserOut.model_validate(user)
    out.tenant_name = user.tenant.name
    return out
