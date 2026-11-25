from __future__ import annotations

from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_ROOT, get_settings


def sync_database_url() -> str:
    return (
        get_settings()
        .database_url.replace(
            "postgresql+asyncpg://",
            "postgresql+psycopg://",
        )
        .replace(
            "sqlite+aiosqlite://",
            "sqlite://",
        )
    )


def upgrade_database() -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    config.set_main_option("sqlalchemy.url", sync_database_url())
    command.upgrade(config, "head")
