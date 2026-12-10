import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update

from app.api.deps import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    CurrentUser,
    DB,
    REFRESH_COOKIE_NAME,
    _verify_csrf,
)
from app.core.config import settings
from app.core.rate_limit import login_throttle
from app.core.security import (
    create_access_token,
    decode_access_token_payload,
    generate_opaque_token,
    hash_password,
    hash_token,
    revoke_jti,
    validate_password_policy,
    verify_password,
)
from app.integrations.email import send_email_detailed
from app.models import RefreshSession, TeamInvite, Tenant, User, UserToken
from app.schemas import (
    AcceptInviteRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
    VerifyEmailRequest,
)
from app.services.audit import record_audit_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _cookie_secure() -> bool:
    return settings.app_env != "development" or settings.public_base_url.startswith("https://")


def _set_auth_cookies(response: Response, access_token: str, raw_refresh: str) -> None:
    secure = _cookie_secure()
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api",
        max_age=settings.access_token_expire_minutes * 60,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/auth",
        max_age=settings.refresh_token_expire_days * 86400,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=generate_opaque_token()[:32],
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=settings.refresh_token_expire_days * 86400,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/api")
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/api/auth")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


def _issue_session(db: DB, response: Response, user: User, request: Request, *, family_id: str | None = None) -> str:
    raw_refresh = generate_opaque_token()
    session = RefreshSession(
        user_id=user.id,
        family_id=family_id or uuid.uuid4().hex,
        token_hash=hash_token(raw_refresh),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
        ip_address=(request.client.host if request.client else "")[:64],
        user_agent=(request.headers.get("user-agent") or "")[:300],
    )
    db.add(session)
    db.flush()
    access = create_access_token(user.id, role=user.role, token_version=user.token_version)
    _set_auth_cookies(response, access, raw_refresh)
    return access


def _send_account_email(to_email: str, subject: str, body: str) -> None:
    if settings.smtp_host:
        send_email_detailed({}, subject, body, to=to_email)
    elif settings.app_env == "development":
        logger.info("[DEV EMAIL] '%s' to %s:\n%s", subject, to_email, body)
    else:
        logger.info("SMTP not configured; skipping email '%s' to %s", subject, to_email)


def _create_user_token(db: DB, user_id: str, purpose: str, ttl_minutes: int) -> str:
    raw = generate_opaque_token()
    tok = UserToken(
        user_id=user_id,
        purpose=purpose,
        token_hash=hash_token(raw),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
    )
    db.add(tok)
    return raw


@router.get("/config")
def auth_config():
    """Public auth configuration used by the login/register screens."""
    return {
        "registration_mode": settings.effective_registration_mode,
        "require_email_verification": bool(settings.require_email_verification or settings.app_env != "development"),
    }


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, request: Request, response: Response, db: DB):
    """Create a new tenant (company) and its owner account when registration is open."""
    mode = settings.effective_registration_mode
    if mode != "open":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Registration is closed" if mode == "closed" else "Registration is invite-only",
        )

    policy_err = validate_password_policy(body.password)
    if policy_err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, policy_err)

    email = body.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")

    needs_verification = bool(settings.require_email_verification or settings.app_env != "development")
    tenant = Tenant(name=body.company_name)
    user = User(
        tenant=tenant,
        email=email,
        full_name=body.full_name,
        hashed_password=hash_password(body.password),
        role="owner",
        email_verified=not needs_verification,
    )
    db.add_all([tenant, user])
    db.flush()

    if needs_verification:
        raw_token = _create_user_token(db, user.id, "email_verify", ttl_minutes=24 * 60)
        record_audit_event(
            db,
            tenant_id=tenant.id,
            actor=user,
            action="auth.register_pending_verification",
            target_type="user",
            target_id=user.id,
            request=request,
        )
        db.commit()
        verify_url = f"{settings.frontend_url.rstrip('/')}/verify-email?token={raw_token}"
        _send_account_email(
            email,
            f"Verify your {settings.app_name} email",
            f"Welcome! Verify your email address by visiting:\n\n{verify_url}\n\nThis link expires in 24 hours.",
        )
        return TokenResponse(access_token="", requires_verification=True)

    access = _issue_session(db, response, user, request)
    record_audit_event(
        db,
        tenant_id=tenant.id,
        actor=user,
        action="auth.register",
        target_type="user",
        target_id=user.id,
        request=request,
    )
    db.commit()
    return TokenResponse(access_token=access)


@router.post("/verify-email")
def verify_email(body: VerifyEmailRequest, request: Request, db: DB):
    now = datetime.now(timezone.utc)
    tok = db.scalar(
        select(UserToken).where(
            UserToken.token_hash == hash_token(body.token),
            UserToken.purpose == "email_verify",
        )
    )
    if not tok or tok.used_at is not None or tok.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Verification link is invalid or has expired")
    user = db.get(User, tok.user_id)
    if not user:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid verification link")
    tok.used_at = now
    user.email_verified = True
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="auth.email_verified",
        target_type="user",
        target_id=user.id,
        request=request,
    )
    db.commit()
    return {"ok": True}


@router.post("/resend-verification")
def resend_verification(body: ResendVerificationRequest, db: DB):
    user = db.scalar(select(User).where(User.email == body.email.lower().strip()))
    if user and user.is_active and not user.email_verified:
        raw_token = _create_user_token(db, user.id, "email_verify", ttl_minutes=24 * 60)
        db.commit()
        verify_url = f"{settings.frontend_url.rstrip('/')}/verify-email?token={raw_token}"
        _send_account_email(
            user.email,
            f"Verify your {settings.app_name} email",
            f"Verify your email address by visiting:\n\n{verify_url}\n\nThis link expires in 24 hours.",
        )
    return {"ok": True, "message": "If your account requires verification, an email has been sent."}


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, response: Response, db: DB):
    email = body.email.lower().strip()
    client_ip = request.client.host if request.client else ""

    if login_throttle.is_locked(email, client_ip):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed login attempts. Please try again later.",
        )

    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not verify_password(body.password, user.hashed_password):
        locked = login_throttle.record_failure(email, client_ip)
        if user:
            record_audit_event(
                db,
                tenant_id=user.tenant_id,
                actor=user,
                action="auth.login_locked" if locked else "auth.login_failed",
                target_type="user",
                target_id=user.id,
                request=request,
                commit=True,
            )
        if locked:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many failed login attempts. Please try again later.",
            )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")

    if not user.email_verified:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Please verify your email address before signing in.")

    login_throttle.clear(email, client_ip)
    access = _issue_session(db, response, user, request)
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="auth.login",
        target_type="user",
        target_id=user.id,
        request=request,
    )
    db.commit()
    return TokenResponse(access_token=access)


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(request: Request, response: Response, db: DB):
    """Rotate HttpOnly refresh token cookie and issue a fresh short-lived access token."""
    _verify_csrf(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token missing")

    now = datetime.now(timezone.utc)
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == hash_token(raw_refresh)))
    if not session:
        _clear_auth_cookies(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh session")

    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        _clear_auth_cookies(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is inactive")

    # Token reuse detection: revoke the entire family if a rotated token is replayed.
    if session.revoked_at is not None:
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.family_id == session.family_id, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        record_audit_event(
            db,
            tenant_id=user.tenant_id,
            actor=user,
            action="auth.refresh_reuse_detected",
            target_type="refresh_session",
            target_id=session.id,
            request=request,
        )
        db.commit()
        _clear_auth_cookies(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session revoked due to token reuse")

    if session.expires_at.replace(tzinfo=timezone.utc) <= now:
        session.revoked_at = now
        db.commit()
        _clear_auth_cookies(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh session expired")

    session.revoked_at = now
    access = _issue_session(db, response, user, request, family_id=session.family_id)
    db.commit()
    return TokenResponse(access_token=access)


@router.post("/logout")
def logout(request: Request, response: Response, db: DB):
    """Revoke current access/refresh tokens and clear auth cookies."""
    access_tok = request.cookies.get(ACCESS_COOKIE_NAME)
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        access_tok = auth_header[7:].strip()

    if access_tok:
        payload = decode_access_token_payload(access_tok)
        if payload and payload.get("jti"):
            revoke_jti(payload["jti"])

    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh:
        session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == hash_token(raw_refresh)))
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(timezone.utc)
            db.commit()

    _clear_auth_cookies(response)
    return {"ok": True}


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordRequest, request: Request, db: DB):
    user = db.scalar(select(User).where(User.email == body.email.lower().strip()))
    if user and user.is_active:
        raw_token = _create_user_token(db, user.id, "password_reset", ttl_minutes=30)
        record_audit_event(
            db,
            tenant_id=user.tenant_id,
            actor=user,
            action="auth.password_reset_requested",
            target_type="user",
            target_id=user.id,
            request=request,
        )
        db.commit()
        reset_url = f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw_token}"
        _send_account_email(
            user.email,
            f"Reset your {settings.app_name} password",
            f"Use this single-use link to reset your password (valid for 30 minutes):\n\n{reset_url}",
        )
    return {"ok": True, "message": "If an account exists for that email, a password reset link has been sent."}


@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest, request: Request, db: DB):
    policy_err = validate_password_policy(body.new_password)
    if policy_err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, policy_err)

    now = datetime.now(timezone.utc)
    tok = db.scalar(
        select(UserToken).where(
            UserToken.token_hash == hash_token(body.token),
            UserToken.purpose == "password_reset",
        )
    )
    if not tok or tok.used_at is not None or tok.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset link is invalid or has expired")

    user = db.get(User, tok.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid reset token")

    tok.used_at = now
    user.hashed_password = hash_password(body.new_password)
    user.token_version += 1
    db.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="auth.password_reset",
        target_type="user",
        target_id=user.id,
        request=request,
    )
    db.commit()
    return {"ok": True}


@router.post("/change-password", response_model=TokenResponse)
def change_password(body: ChangePasswordRequest, request: Request, response: Response, user: CurrentUser, db: DB):
    if not verify_password(body.current_password, user.hashed_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    policy_err = validate_password_policy(body.new_password)
    if policy_err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, policy_err)

    now = datetime.now(timezone.utc)
    user.hashed_password = hash_password(body.new_password)
    user.token_version += 1
    db.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    access = _issue_session(db, response, user, request)
    record_audit_event(
        db,
        tenant_id=user.tenant_id,
        actor=user,
        action="auth.password_change",
        target_type="user",
        target_id=user.id,
        request=request,
    )
    db.commit()
    return TokenResponse(access_token=access)


@router.post("/accept-invite", response_model=TokenResponse, status_code=201)
def accept_invite(body: AcceptInviteRequest, request: Request, response: Response, db: DB):
    policy_err = validate_password_policy(body.password)
    if policy_err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, policy_err)

    now = datetime.now(timezone.utc)
    invite = db.scalar(select(TeamInvite).where(TeamInvite.token_hash == hash_token(body.token)))
    if not invite or invite.accepted_at is not None or invite.expires_at.replace(tzinfo=timezone.utc) <= now:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invitation link is invalid or has expired")

    if db.scalar(select(User).where(User.email == invite.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    user = User(
        tenant_id=invite.tenant_id,
        email=invite.email.lower(),
        full_name=body.full_name,
        hashed_password=hash_password(body.password),
        role=invite.role,
        email_verified=True,
    )
    db.add(user)
    db.flush()
    invite.accepted_at = now
    access = _issue_session(db, response, user, request)
    record_audit_event(
        db,
        tenant_id=invite.tenant_id,
        actor=user,
        action="team.invite_accepted",
        target_type="user",
        target_id=user.id,
        request=request,
        meta={"role": invite.role},
    )
    db.commit()
    return TokenResponse(access_token=access)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    out = UserOut.model_validate(user)
    out.tenant_name = user.tenant.name
    return out
