"""Add FTS tsv column, usage_logs table, and tenant quotas

Revision ID: c9e5f2a3b4d6
Revises: b8f4e1d2c3a5
Create Date: 2026-11-16 12:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR


# revision identifiers, used by Alembic.
revision: str = 'c9e5f2a3b4d6'
down_revision: Union[str, Sequence[str], None] = 'b8f4e1d2c3a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Tenant quotas
    op.add_column('tenants', sa.Column('monthly_token_quota', sa.Integer(), nullable=False, server_default='1000000'))
    op.add_column('tenants', sa.Column('daily_message_quota', sa.Integer(), nullable=False, server_default='1000'))

    # 2. Knowledge chunks FTS tsv column and GIN index
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.add_column('knowledge_chunks', sa.Column('tsv', TSVECTOR, nullable=True))
        op.create_index(
            'ix_knowledge_chunks_tsv_gin',
            'knowledge_chunks',
            ['tsv'],
            unique=False,
            postgresql_using='gin',
        )
    else:
        op.add_column('knowledge_chunks', sa.Column('tsv', sa.Text(), nullable=True))

    # 3. Usage logs table
    op.create_table(
        'usage_logs',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('tenant_id', sa.String(length=36), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('chatbot_id', sa.String(length=36), sa.ForeignKey('chatbots.id', ondelete='CASCADE'), nullable=False),
        sa.Column('conversation_id', sa.String(length=36), sa.ForeignKey('conversations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('provider', sa.String(length=50), nullable=False),
        sa.Column('model', sa.String(length=100), nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('completion_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_tokens', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('cost_usd', sa.Float(), nullable=False, server_default='0.0'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index(op.f('ix_usage_logs_tenant_id'), 'usage_logs', ['tenant_id'], unique=False)
    op.create_index(op.f('ix_usage_logs_chatbot_id'), 'usage_logs', ['chatbot_id'], unique=False)
    op.create_index(op.f('ix_usage_logs_conversation_id'), 'usage_logs', ['conversation_id'], unique=False)


def downgrade() -> None:
    op.drop_table('usage_logs')
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.drop_index('ix_knowledge_chunks_tsv_gin', table_name='knowledge_chunks')
    op.drop_column('knowledge_chunks', 'tsv')
    op.drop_column('tenants', 'daily_message_quota')
    op.drop_column('tenants', 'monthly_token_quota')
