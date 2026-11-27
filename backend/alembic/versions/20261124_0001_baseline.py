"""Adopt the existing schema as the Alembic baseline.

Revision ID: 20261124_0001
Revises:
"""

from alembic import op

from app.db.base import Base
from app.db import models  # noqa: F401


revision = "20261124_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    pass
