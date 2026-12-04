"""phase 3 tenant plan, message feedback, and unanswered questions

Revision ID: g4b9c0d1e2f3
Revises: f3a8b9c0d1e2
Create Date: 2026-12-04 09:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "g4b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "f3a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("plan", sa.String(30), nullable=False, server_default="pro"))
    op.add_column("messages", sa.Column("feedback_rating", sa.String(10), nullable=True))
    op.add_column("messages", sa.Column("feedback_comment", sa.Text(), nullable=False, server_default=""))
    op.add_column("messages", sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "unanswered_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chatbot_id", sa.String(36), sa.ForeignKey("chatbots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False, server_default="no_knowledge"),
        sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_unanswered_questions_tenant_id", "unanswered_questions", ["tenant_id"])
    op.create_index("ix_unanswered_questions_chatbot_id", "unanswered_questions", ["chatbot_id"])
    op.create_index("ix_unanswered_questions_conversation_id", "unanswered_questions", ["conversation_id"])


def downgrade() -> None:
    for idx in ("ix_unanswered_questions_conversation_id", "ix_unanswered_questions_chatbot_id", "ix_unanswered_questions_tenant_id"):
        op.drop_index(idx, table_name="unanswered_questions")
    op.drop_table("unanswered_questions")
    op.drop_column("messages", "feedback_at")
    op.drop_column("messages", "feedback_comment")
    op.drop_column("messages", "feedback_rating")
    op.drop_column("tenants", "plan")
