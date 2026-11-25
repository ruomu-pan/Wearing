"""Add authentication and quota fields.

Revision ID: 20261124_0002
Revises: 20261124_0001
"""

from alembic import op
import sqlalchemy as sa


revision = "20261124_0002"
down_revision = "20261124_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("user_profiles")}
    if "email" not in columns:
        op.add_column("user_profiles", sa.Column("email", sa.String(320), nullable=True))
    if "password_hash" not in columns:
        op.add_column(
            "user_profiles",
            sa.Column("password_hash", sa.String(255), nullable=True),
        )
    indexes = {index["name"] for index in inspector.get_indexes("user_profiles")}
    if "ix_user_profiles_email" not in indexes:
        op.create_index(
            "ix_user_profiles_email",
            "user_profiles",
            ["email"],
            unique=True,
        )


def downgrade() -> None:
    pass
