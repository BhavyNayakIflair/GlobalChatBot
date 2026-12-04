from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_token
from app.models import AuditLog, RefreshSession, TeamInvite, User, UserToken
from scripts.bootstrap_owner import bootstrap_owner


def test_registration_modes_and_email_verification(client, monkeypatch):
    monkeypatch.setattr(settings, "registration_mode", "invite_only")
    res = client.post(
        "/api/auth/register",
        json={"company_name": "X", "email": "inv@example.com", "password": "Password1"},
    )
    assert res.status_code == 403

    monkeypatch.setattr(settings, "registration_mode", "closed")
    res = client.post(
        "/api/auth/register",
        json={"company_name": "X", "email": "closed@example.com", "password": "Password1"},
    )
    assert res.status_code == 403

    # Open mode with email verification enabled
    monkeypatch.setattr(settings, "registration_mode", "open")
    monkeypatch.setattr(settings, "require_email_verification", True)
    reg = client.post(
        "/api/auth/register",
        json={"company_name": "Verify Co", "email": "ver@example.com", "password": "Password1"},
    )
    assert reg.status_code == 201
    assert reg.json()["requires_verification"] is True
    assert reg.json()["access_token"] == ""

    # Login blocked until verified
    assert client.post("/api/auth/login", json={"email": "ver@example.com", "password": "Password1"}).status_code == 403

    # Issue a known verification token and verify
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "ver@example.com"))
        tok = db.scalar(select(UserToken).where(UserToken.user_id == user.id, UserToken.purpose == "email_verify"))
        assert tok is not None
        raw = "known-verify-token-12345"
        tok.token_hash = hash_token(raw)
        db.commit()

    v_res = client.post("/api/auth/verify-email", json={"token": "known-verify-token-12345"})
    assert v_res.status_code == 200
    # Single-use: second verification fails
    assert client.post("/api/auth/verify-email", json={"token": "known-verify-token-12345"}).status_code == 400

    # Login now succeeds
    assert client.post("/api/auth/login", json={"email": "ver@example.com", "password": "Password1"}).status_code == 200


def test_bootstrap_owner_and_password_policy(client):
    user = bootstrap_owner(email="boot@example.com", password="Password1", company="Boot Corp")
    assert user is not None
    assert user.role == "owner"
    # Second call skips when users exist
    assert bootstrap_owner(email="boot2@example.com", password="Password1", company="Boot2") is None

    # Weak password rejected
    res = client.post(
        "/api/auth/register",
        json={"company_name": "Weak", "email": "weak@example.com", "password": "onlyletters"},
    )
    assert res.status_code == 422


def test_cookie_csrf_and_refresh_rotation_reuse_detection(client, auth):
    # Register sets cookies in TestClient
    login_res = client.post("/api/auth/login", json={"email": "owner@example.com", "password": "password123"})
    assert login_res.status_code == 200
    assert "gcb_access_token" in client.cookies
    assert "gcb_refresh_token" in client.cookies
    assert "gcb_csrf_token" in client.cookies
    csrf = client.cookies.get("gcb_csrf_token")
    old_refresh = client.cookies.get("gcb_refresh_token")

    # GET works via cookie without CSRF header
    assert client.get("/api/auth/me").status_code == 200

    # Mutating cookie-authenticated request without X-CSRF-Token is rejected
    assert client.post("/api/chatbots", json={"name": "No CSRF"}).status_code == 403

    # With matching X-CSRF-Token it succeeds
    created = client.post("/api/chatbots", json={"name": "With CSRF"}, headers={"X-CSRF-Token": csrf})
    assert created.status_code == 201

    # Refresh rotates token
    ref = client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert ref.status_code == 200
    new_refresh = client.cookies.get("gcb_refresh_token")
    assert new_refresh != old_refresh

    # Replay of old refresh token revokes the entire session family!
    client.cookies.set("gcb_refresh_token", old_refresh)
    replay = client.post("/api/auth/refresh", headers={"X-CSRF-Token": client.cookies.get("gcb_csrf_token")})
    assert replay.status_code == 401

    with SessionLocal() as db:
        replayed = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == hash_token(old_refresh)))
        assert replayed is not None
        active_in_family = db.scalars(
            select(RefreshSession).where(
                RefreshSession.family_id == replayed.family_id,
                RefreshSession.revoked_at.is_(None),
            )
        ).all()
        assert active_in_family == []


def test_login_lockout_and_password_reset_flow(client, auth, monkeypatch):
    monkeypatch.setattr(settings, "login_attempts_limit", 3)
    for _ in range(2):
        assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "wrong"}).status_code == 401
    # 3rd failure locks account
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "wrong"}).status_code == 429
    # Even correct password is blocked during lockout
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "password123"}).status_code == 429

    # Forgot + reset password clears lock & invalidates old password
    assert client.post("/api/auth/forgot-password", json={"email": "owner@example.com"}).status_code == 200
    with SessionLocal() as db:
        tok = db.scalar(select(UserToken).where(UserToken.purpose == "password_reset"))
        assert tok is not None
        raw = "reset-secret-token-999"
        tok.token_hash = hash_token(raw)
        db.commit()

    reset_res = client.post("/api/auth/reset-password", json={"token": "reset-secret-token-999", "new_password": "NewPassword9"})
    assert reset_res.status_code == 200
    # Single use
    assert client.post("/api/auth/reset-password", json={"token": "reset-secret-token-999", "new_password": "NewPassword9"}).status_code == 400

    # Clear throttle to verify new password works and old password fails
    from app.core.rate_limit import login_throttle
    login_throttle.reset()
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "password123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "owner@example.com", "password": "NewPassword9"}).status_code == 200

    # Change password
    me_res = client.post(
        "/api/auth/change-password",
        json={"current_password": "NewPassword9", "new_password": "FinalPassword7"},
        headers={"X-CSRF-Token": client.cookies.get("gcb_csrf_token")},
    )
    assert me_res.status_code == 200


def test_team_invites_roles_matrix_and_audit_logs(client, auth, chatbot):
    # Owner invites a member and an admin
    inv_member = client.post(
        "/api/team/invites",
        json={"email": "member@example.com", "role": "member"},
        headers=auth,
    )
    assert inv_member.status_code == 201
    member_token = inv_member.json()["invite_url"].split("token=")[-1]

    inv_admin = client.post(
        "/api/team/invites",
        json={"email": "admin@example.com", "role": "admin"},
        headers=auth,
    )
    assert inv_admin.status_code == 201
    admin_token = inv_admin.json()["invite_url"].split("token=")[-1]

    # Accept invites
    mem_auth = {
        "Authorization": f"Bearer {client.post('/api/auth/accept-invite', json={'token': member_token, 'full_name': 'Mem', 'password': 'Password1'}).json()['access_token']}"
    }
    adm_auth = {
        "Authorization": f"Bearer {client.post('/api/auth/accept-invite', json={'token': admin_token, 'full_name': 'Adm', 'password': 'Password1'}).json()['access_token']}"
    }

    # Member: read-only on chatbots/integrations/knowledge/conversations/team
    assert client.get("/api/chatbots", headers=mem_auth).status_code == 200
    assert client.get(f"/api/chatbots/{chatbot['id']}/integrations", headers=mem_auth).status_code == 200
    assert client.get("/api/conversations", headers=mem_auth).status_code == 200
    assert client.get("/api/team/users", headers=mem_auth).status_code == 200

    assert client.post("/api/chatbots", json={"name": "Nope"}, headers=mem_auth).status_code == 403
    assert client.patch(f"/api/chatbots/{chatbot['id']}", json={"name": "Nope"}, headers=mem_auth).status_code == 403
    assert client.delete(f"/api/chatbots/{chatbot['id']}", headers=mem_auth).status_code == 403
    assert client.post(
        f"/api/chatbots/{chatbot['id']}/knowledge/text",
        json={"title": "T", "content": "C"},
        headers=mem_auth,
    ).status_code == 403
    assert client.post(
        f"/api/chatbots/{chatbot['id']}/integrations",
        json={"type": "booking", "config": {"booking_url": "https://cal.com/x"}},
        headers=mem_auth,
    ).status_code == 403
    assert client.get("/api/audit-logs", headers=mem_auth).status_code == 403
    assert client.post("/api/team/invites", json={"email": "x@example.com", "role": "member"}, headers=mem_auth).status_code == 403

    # Admin: can manage chatbots/knowledge/integrations & view audit logs, CANNOT manage team users/invites
    adm_bot = client.post("/api/chatbots", json={"name": "Admin Bot"}, headers=adm_auth)
    assert adm_bot.status_code == 201
    assert client.get("/api/audit-logs", headers=adm_auth).status_code == 200
    assert client.post("/api/team/invites", json={"email": "y@example.com", "role": "member"}, headers=adm_auth).status_code == 403

    # Owner: can change member role & deactivate, cannot deactivate/demote last active owner
    users = client.get("/api/team/users", headers=auth).json()
    owner_user = next(u for u in users if u["role"] == "owner")
    member_user = next(u for u in users if u["email"] == "member@example.com")

    assert client.patch(f"/api/team/users/{owner_user['id']}", json={"role": "admin"}, headers=auth).status_code == 400
    assert client.patch(f"/api/team/users/{member_user['id']}", json={"role": "admin"}, headers=auth).status_code == 200
    assert client.patch(f"/api/team/users/{member_user['id']}", json={"is_active": False}, headers=auth).status_code == 200

    # Deactivated member's token is rejected immediately
    assert client.get("/api/chatbots", headers=mem_auth).status_code == 401

    # Audit logs contain key actions
    logs = client.get("/api/audit-logs", headers=auth).json()
    actions = {l["action"] for l in logs}
    assert {"auth.register", "team.invite_created", "team.invite_accepted", "team.user_updated"} <= actions
