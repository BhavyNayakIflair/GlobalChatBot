"""phase 6 composite performance indexes for conversations, messages, usage_logs, chunks, and integration_calls

Revision ID: j7e2f3a4b5c6
Revises: i6d1e2f3a4b5
Create Date: 2026-12-04 10:30:00.000000
"""

from typing import Sequence, Union

from alembic import op

revision: str = "j7e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "i6d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_conversations_bot_updated", "conversations", ["chatbot_id", "updated_at"])
    op.create_index("ix_conversations_bot_status", "conversations", ["chatbot_id", "status"])
    op.create_index("ix_messages_conv_created", "messages", ["conversation_id", "created_at"])
    op.create_index("ix_messages_conv_role", "messages", ["conversation_id", "role"])
    op.create_index("ix_usage_logs_tenant_created", "usage_logs", ["tenant_id", "created_at"])
    op.create_index("ix_usage_logs_bot_created", "usage_logs", ["chatbot_id", "created_at"])
    op.create_index("ix_knowledge_chunks_bot_model", "knowledge_chunks", ["chatbot_id", "embedding_model"])
    op.create_index("ix_integration_calls_bot_created", "integration_calls", ["chatbot_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_integration_calls_bot_created", table_name="integration_calls")
    op.drop_index("ix_knowledge_chunks_bot_model", table_name="knowledge_chunks")
    op.drop_index("ix_usage_logs_bot_created", table_name="usage_logs")
    op.drop_index("ix_usage_logs_tenant_created", table_name="usage_logs")
    op.drop_index("ix_messages_conv_role", table_name="messages")
    op.drop_index("ix_messages_conv_created", table_name="messages")
    op.drop_index("ix_conversations_bot_status", table_name="conversations")
    op.drop_index("ix_conversations_bot_updated", table_name="conversations")
