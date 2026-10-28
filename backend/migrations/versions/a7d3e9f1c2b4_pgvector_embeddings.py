"""pgvector embeddings on knowledge chunks

Revision ID: a7d3e9f1c2b4
Revises: cb69bd770e1c
Create Date: 2026-10-15 12:00:00.000000

Requires the pgvector extension (>= 0.8) on the server, e.g. the pgvector/pgvector:pg17 image.
The vector size comes from EMBEDDING_DIMENSIONS at migration time. HNSW indexes support at most
2000 dimensions.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from app.core.config import settings


# revision identifiers, used by Alembic.
revision: str = 'a7d3e9f1c2b4'
down_revision: Union[str, Sequence[str], None] = 'cb69bd770e1c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column('knowledge_chunks', sa.Column('embedding', Vector(settings.embedding_dimensions), nullable=True))
    op.add_column('knowledge_chunks', sa.Column('embedding_model', sa.String(length=100), nullable=True))
    op.create_index(
        'ix_knowledge_chunks_embedding_hnsw',
        'knowledge_chunks',
        ['embedding'],
        unique=False,
        postgresql_using='hnsw',
        postgresql_ops={'embedding': 'vector_cosine_ops'},
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_knowledge_chunks_embedding_hnsw', table_name='knowledge_chunks')
    op.drop_column('knowledge_chunks', 'embedding_model')
    op.drop_column('knowledge_chunks', 'embedding')
