"""phase 4 knowledge ingestion metadata, content hash, sync schedule, and chunk citations

Revision ID: h5c0d1e2f3a4
Revises: g4b9c0d1e2f3
Create Date: 2026-12-04 09:30:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "h5c0d1e2f3a4"
down_revision: Union[str, Sequence[str], None] = "g4b9c0d1e2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("knowledge_documents", sa.Column("content_hash", sa.String(64), nullable=False, server_default=""))
    op.add_column("knowledge_documents", sa.Column("status", sa.String(30), nullable=False, server_default="ready"))
    op.add_column("knowledge_documents", sa.Column("sync_interval_hours", sa.Integer(), nullable=True))
    op.add_column("knowledge_documents", sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("knowledge_documents", sa.Column("next_sync_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "knowledge_documents",
        sa.Column("meta", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )
    op.create_index("ix_knowledge_documents_content_hash", "knowledge_documents", ["content_hash"])

    op.add_column(
        "knowledge_chunks",
        sa.Column("source_meta", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )


def downgrade() -> None:
    op.drop_column("knowledge_chunks", "source_meta")
    op.drop_index("ix_knowledge_documents_content_hash", table_name="knowledge_documents")
    op.drop_column("knowledge_documents", "meta")
    op.drop_column("knowledge_documents", "next_sync_at")
    op.drop_column("knowledge_documents", "last_synced_at")
    op.drop_column("knowledge_documents", "sync_interval_hours")
    op.drop_column("knowledge_documents", "status")
    op.drop_column("knowledge_documents", "content_hash")
