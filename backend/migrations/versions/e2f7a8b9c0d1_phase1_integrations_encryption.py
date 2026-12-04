"""phase 1 integrations delivery diagnostics, job retry timing, and secret encryption

Revision ID: e2f7a8b9c0d1
Revises: d1f6a7b8c9e0
Create Date: 2026-12-04 08:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.integrations import decrypt_integration_config, encrypt_integration_config

revision: str = "e2f7a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "d1f6a7b8c9e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("integration_calls") as batch_op:
        batch_op.alter_column("conversation_id", existing_type=sa.String(36), nullable=True)
        batch_op.add_column(sa.Column("status_code", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("latency_ms", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("error_code", sa.String(50), nullable=False, server_default=""))

    op.add_column("jobs", sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True))

    # Encrypt existing integration secrets in place (idempotent).
    conn = op.get_bind()
    integrations = sa.table(
        "integrations",
        sa.column("id", sa.String(36)),
        sa.column("type", sa.String(50)),
        sa.column("config", sa.JSON()),
    )
    rows = conn.execute(sa.select(integrations.c.id, integrations.c.type, integrations.c.config)).all()
    for row_id, int_type, config in rows:
        if not config:
            continue
        encrypted = encrypt_integration_config(int_type, config)
        if encrypted != config:
            conn.execute(
                integrations.update().where(integrations.c.id == row_id).values(config=encrypted)
            )


def downgrade() -> None:
    conn = op.get_bind()
    integrations = sa.table(
        "integrations",
        sa.column("id", sa.String(36)),
        sa.column("type", sa.String(50)),
        sa.column("config", sa.JSON()),
    )
    rows = conn.execute(sa.select(integrations.c.id, integrations.c.type, integrations.c.config)).all()
    for row_id, int_type, config in rows:
        if not config:
            continue
        try:
            decrypted = decrypt_integration_config(int_type, config)
            if decrypted != config:
                conn.execute(
                    integrations.update().where(integrations.c.id == row_id).values(config=decrypted)
                )
        except Exception:
            pass

    op.drop_column("jobs", "next_retry_at")

    # Remove calls without conversation_id before restoring non-null constraint
    conn.execute(sa.text("DELETE FROM integration_calls WHERE conversation_id IS NULL"))
    with op.batch_alter_table("integration_calls") as batch_op:
        batch_op.drop_column("error_code")
        batch_op.drop_column("latency_ms")
        batch_op.drop_column("status_code")
        batch_op.alter_column("conversation_id", existing_type=sa.String(36), nullable=False)
