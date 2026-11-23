"""add integration call audit"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "d1f6a7b8c9e0"
down_revision: Union[str, Sequence[str], None] = "c9e5f2a3b4d6"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "integration_calls",
        sa.Column("chatbot_id", sa.String(36), nullable=False),
        sa.Column("conversation_id", sa.String(36), nullable=False),
        sa.Column("integration_id", sa.String(36), nullable=True),
        sa.Column("integration_type", sa.String(50), nullable=False),
        sa.Column("integration_name", sa.String(200), nullable=False),
        sa.Column("crm_type", sa.String(100), nullable=False),
        sa.Column("api_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("request_meta", sa.JSON(), nullable=False),
        sa.Column("response_meta", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["chatbot_id"], ["chatbots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["integration_id"], ["integrations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("chatbot_id", "conversation_id", "integration_id"):
        op.create_index(f"ix_integration_calls_{column}", "integration_calls", [column])

def downgrade() -> None:
    for column in ("integration_id", "conversation_id", "chatbot_id"):
        op.drop_index(f"ix_integration_calls_{column}", table_name="integration_calls")
    op.drop_table("integration_calls")
