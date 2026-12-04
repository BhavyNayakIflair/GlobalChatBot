"""phase 5 conversation takeover, assignment, status, and tenant data retention

Revision ID: i6d1e2f3a4b5
Revises: h5c0d1e2f3a4
Create Date: 2026-12-04 10:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "i6d1e2f3a4b5"
down_revision: Union[str, Sequence[str], None] = "h5c0d1e2f3a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("retention_days", sa.Integer(), nullable=True))
    op.add_column(
        "conversations",
        sa.Column("assigned_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column(
        "conversations",
        sa.Column("bot_paused", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_conversations_assigned_user_id", "conversations", ["assigned_user_id"])


def downgrade() -> None:
    op.drop_index("ix_conversations_assigned_user_id", table_name="conversations")
    op.drop_column("conversations", "bot_paused")
    op.drop_column("conversations", "assigned_user_id")
    op.drop_column("tenants", "retention_days")
