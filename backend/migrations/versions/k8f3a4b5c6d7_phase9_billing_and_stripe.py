"""phase 9 stripe billing fields and webhook idempotency ledger

Revision ID: k8f3a4b5c6d7
Revises: j7e2f3a4b5c6
Create Date: 2026-12-10 17:10:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "k8f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "j7e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("stripe_customer_id", sa.String(length=120), nullable=True))
    op.add_column("tenants", sa.Column("stripe_subscription_id", sa.String(length=120), nullable=True))
    op.add_column(
        "tenants",
        sa.Column("subscription_status", sa.String(length=40), nullable=False, server_default="inactive"),
    )
    op.create_index("ix_tenants_stripe_customer_id", "tenants", ["stripe_customer_id"], unique=False)

    op.create_table(
        "billing_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("stripe_event_id", sa.String(length=120), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stripe_event_id"),
    )
    op.create_index("ix_billing_events_stripe_event_id", "billing_events", ["stripe_event_id"], unique=True)
    op.create_index("ix_billing_events_tenant_id", "billing_events", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_billing_events_tenant_id", table_name="billing_events")
    op.drop_index("ix_billing_events_stripe_event_id", table_name="billing_events")
    op.drop_table("billing_events")
    op.drop_index("ix_tenants_stripe_customer_id", table_name="tenants")
    op.drop_column("tenants", "subscription_status")
    op.drop_column("tenants", "stripe_subscription_id")
    op.drop_column("tenants", "stripe_customer_id")
