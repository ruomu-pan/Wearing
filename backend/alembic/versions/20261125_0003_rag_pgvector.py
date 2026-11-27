"""Add pgvector embeddings and RAG metadata.

Revision ID: 20261125_0003
Revises: 20261124_0002
"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision = "20261125_0003"
down_revision = "20261124_0002"
branch_labels = None
depends_on = None


def _column_names(bind) -> set[str]:
    return {
        column["name"]
        for column in sa.inspect(bind).get_columns("knowledge_chunks")
    }


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    columns = _column_names(bind)

    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    embedding_type = Vector(512) if is_postgres else sa.JSON()
    if "embedding_v2" not in columns:
        op.add_column(
            "knowledge_chunks",
            sa.Column("embedding_v2", embedding_type, nullable=True),
        )
    if "embedding_model" not in columns:
        op.add_column(
            "knowledge_chunks",
            sa.Column("embedding_model", sa.String(120), nullable=True),
        )
    if "embedding_version" not in columns:
        op.add_column(
            "knowledge_chunks",
            sa.Column("embedding_version", sa.String(80), nullable=True),
        )
    if "content_hash" not in columns:
        op.add_column(
            "knowledge_chunks",
            sa.Column("content_hash", sa.String(64), nullable=True),
        )

    indexes = {
        index["name"]
        for index in sa.inspect(bind).get_indexes("knowledge_chunks")
    }
    if "ix_knowledge_chunks_content_hash" not in indexes:
        op.create_index(
            "ix_knowledge_chunks_content_hash",
            "knowledge_chunks",
            ["content_hash"],
        )

    if is_postgres:
        op.execute(
            """
            CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_hnsw
            ON knowledge_chunks
            USING hnsw (embedding_v2 vector_cosine_ops)
            """
        )


def downgrade() -> None:
    pass
