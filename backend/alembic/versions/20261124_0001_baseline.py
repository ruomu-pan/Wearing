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
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    pass
