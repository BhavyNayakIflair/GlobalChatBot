from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select, update

from app.api.deps import DB, require_role
from app.core.config import settings
from app.core.security import generate_opaque_token, hash_token
from app.integrations.email import send_email_detailed
from app.models import AuditLog, RefreshSession, TeamInvite, User
from app.schemas import AuditLogOut, TeamInviteCreate, TeamInviteOut, TeamUserUpdate, UserOut
from app.services.audit import record_audit_event
from app.services.billing import enforce_seat_limit

router = APIRouter(tags=["team & audit"])


@router.get("/team/users", response_model=list[UserOut])
def list_team_users(
    db: DB,
    user: User = Depends(require_role("owner", "admin", "member")),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    users = list(
        db.scalars(
            select(User)
            .where(User.tenant_id == user.tenant_id)
            .order_by(User.created_at.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    out = []
    for u in users:
        item = UserOut.model_validate(u)
        item.tenant_name = user.tenant.name
        out.append(item)
    return out


@router.patch("/team/users/{target_user_id}", response_model=UserOut)
def update_team_user(
    target_user_id: str,
    body: TeamUserUpdate,
    request: Request,
    db: DB,
    actor: User = Depends(require_role("owner")),
):
    target = db.get(User, target_user_id)
    if not target or target.tenant_id != actor.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    if target.id == actor.id and body.is_active is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot deactivate your own account")

    # Ensure at least one active owner remains in the workspace
    demoting_owner = target.role == "owner" and body.role is not None and body.role != "owner"
    deactivating_owner = target.role == "owner" and body.is_active is False
    if demoting_owner or deactivating_owner:
        active_owners = db.scalar(
            select(func.count(User.id)).where(
                User.tenant_id == actor.tenant_id,
                User.role == "owner",
                User.is_active.is_(True),
            )
        ) or 0
        if active_owners <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Workspace must keep at least one active owner")

    changes = {}
    if body.role is not None and body.role != target.role:
        changes["role"] = {"from": target.role, "to": body.role}
        target.role = body.role
    if body.is_active is not None and body.is_active != target.is_active:
        changes["is_active"] = {"from": target.is_active, "to": body.is_active}
        target.is_active = body.is_active

    if changes:
        target.token_version += 1
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.user_id == target.id, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
        record_audit_event(
            db,
            tenant_id=actor.tenant_id,
            actor=actor,
            action="team.user_updated",
            target_type="user",
            target_id=target.id,
            request=request,
            meta={"target_email": target.email, "changes": changes},
        )
        db.commit()
        db.refresh(target)

    out = UserOut.model_validate(target)
    out.tenant_name = actor.tenant.name
    return out


@router.get("/team/invites", response_model=list[TeamInviteOut])
def list_invites(
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
    limit: int = Query(100, ge=1, le=200),
):
    rows = list(
        db.scalars(
            select(TeamInvite)
            .where(TeamInvite.tenant_id == user.tenant_id)
            .order_by(TeamInvite.created_at.desc())
            .limit(limit)
        ).all()
    )
    return [TeamInviteOut.model_validate(r) for r in rows]


@router.post("/team/invites", response_model=TeamInviteOut, status_code=201)
def create_invite(
    body: TeamInviteCreate,
    request: Request,
    db: DB,
    actor: User = Depends(require_role("owner")),
):
    enforce_seat_limit(db, actor.tenant)
    email = body.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists")

    raw_token = generate_opaque_token()
    invite = TeamInvite(
        tenant_id=actor.tenant_id,
        email=email,
        role=body.role,
        token_hash=hash_token(raw_token),
        invited_by_user_id=actor.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invite)
    db.flush()

    record_audit_event(
        db,
        tenant_id=actor.tenant_id,
        actor=actor,
        action="team.invite_created",
        target_type="team_invite",
        target_id=invite.id,
        request=request,
        meta={"email": email, "role": body.role},
    )
    db.commit()
    db.refresh(invite)

    invite_url = f"{settings.frontend_url.rstrip('/')}/accept-invite?token={raw_token}"
    if settings.smtp_host:
        send_email_detailed(
            {},
            f"You're invited to {actor.tenant.name} on {settings.app_name}",
            f"{actor.full_name or actor.email} invited you as '{body.role}'.\n\nAccept the invitation:\n{invite_url}\n\nThis link expires in 7 days.",
            to=email,
        )

    out = TeamInviteOut.model_validate(invite)
    if settings.app_env == "development" or not settings.smtp_host:
        out.invite_url = invite_url
    return out


@router.delete("/team/invites/{invite_id}", status_code=204)
def revoke_invite(
    invite_id: str,
    request: Request,
    db: DB,
    actor: User = Depends(require_role("owner")),
):
    invite = db.get(TeamInvite, invite_id)
    if not invite or invite.tenant_id != actor.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invite not found")
    record_audit_event(
        db,
        tenant_id=actor.tenant_id,
        actor=actor,
        action="team.invite_revoked",
        target_type="team_invite",
        target_id=invite.id,
        request=request,
        meta={"email": invite.email},
    )
    db.delete(invite)
    db.commit()


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    db: DB,
    user: User = Depends(require_role("owner", "admin")),
    action: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    stmt = select(AuditLog).where(AuditLog.tenant_id == user.tenant_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())
