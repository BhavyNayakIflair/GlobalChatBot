"""Bootstrap the initial workspace owner when REGISTRATION_MODE is invite_only or closed.

Usage:
    python -m scripts.bootstrap_owner --email owner@company.com --password StrongPass1 --company "Acme Inc"
Or via env vars:
    BOOTSTRAP_OWNER_EMAIL, BOOTSTRAP_OWNER_PASSWORD, BOOTSTRAP_COMPANY_NAME
"""

import argparse
import logging

from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password, validate_password_policy
from app.models import Tenant, User
from app.services.audit import record_audit_event

logger = logging.getLogger(__name__)


def bootstrap_owner(*, email: str, password: str, company: str, full_name: str = "Workspace Owner") -> User | None:
    email = email.strip().lower()
    if not email or not password or not company:
        raise ValueError("email, password, and company are required")
    policy_err = validate_password_policy(password)
    if policy_err:
        raise ValueError(policy_err)

    with SessionLocal() as db:
        existing = db.scalar(select(User).where(User.email == email))
        if existing:
            logger.info("Owner %s already exists; skipping bootstrap", email)
            return existing
        user_count = db.scalar(select(func.count(User.id))) or 0
        if user_count > 0:
            logger.info("Users already exist in database; skipping env bootstrap")
            return None

        tenant = Tenant(name=company.strip())
        user = User(
            tenant=tenant,
            email=email,
            full_name=full_name.strip(),
            hashed_password=hash_password(password),
            role="owner",
            is_active=True,
            email_verified=True,
        )
        db.add_all([tenant, user])
        db.flush()
        record_audit_event(
            db,
            tenant_id=tenant.id,
            actor=user,
            action="auth.bootstrap_owner",
            target_type="user",
            target_id=user.id,
        )
        db.commit()
        db.refresh(user)
        logger.info("Bootstrapped owner %s for workspace '%s'", email, company)
        return user


def ensure_bootstrap_owner() -> None:
    if settings.bootstrap_owner_email and settings.bootstrap_owner_password:
        try:
            bootstrap_owner(
                email=settings.bootstrap_owner_email,
                password=settings.bootstrap_owner_password,
                company=settings.bootstrap_company_name or "Workspace",
            )
        except Exception as exc:
            logger.warning("Bootstrap owner skipped: %s", exc)


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap initial workspace owner")
    parser.add_argument("--email", default=settings.bootstrap_owner_email, required=not settings.bootstrap_owner_email)
    parser.add_argument(
        "--password", default=settings.bootstrap_owner_password, required=not settings.bootstrap_owner_password
    )
    parser.add_argument("--company", default=settings.bootstrap_company_name or "Workspace")
    parser.add_argument("--name", default="Workspace Owner")
    args = parser.parse_args()
    user = bootstrap_owner(email=args.email, password=args.password, company=args.company, full_name=args.name)
    if user:
        print(f"Owner ready: {user.email} (tenant_id={user.tenant_id})")
    else:
        print("Bootstrap skipped (users already exist).")


if __name__ == "__main__":
    main()
