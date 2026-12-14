from __future__ import annotations

import asyncio
import logging
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph_builder import clear_graph_cache
from app.core.config import get_settings


logger = logging.getLogger(__name__)


def to_psycopg_url(database_url: str) -> str:
    return (
        database_url.replace(
            "postgresql+asyncpg://",
            "postgresql://",
        )
        .replace(
            "postgresql+psycopg://",
            "postgresql://",
        )
    )


class CheckpointerManager:
    """Owns the process-wide LangGraph checkpointer and its pool."""

    def __init__(self) -> None:
        self._saver: Any | None = None
        self._pool: Any | None = None
        self._backend: str = "uninitialized"
        self._lock = asyncio.Lock()

    @property
    def backend(self) -> str:
        return self._backend

    def get(self) -> Any | None:
        return self._saver

    async def initialize(self, database_url: str | None = None) -> Any | None:
        settings = get_settings()
        resolved_url = database_url or settings.database_url
        async with self._lock:
            if self._saver is not None:
                return self._saver
            if not settings.checkpoint_enabled:
                self._backend = "disabled"
                return None
            clear_graph_cache()
            if resolved_url.startswith("sqlite"):
                self._saver = InMemorySaver()
                self._backend = "memory"
                logger.info(
                    "checkpoint_initialized backend=memory reason=sqlite"
                )
                return self._saver

            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import AsyncConnectionPool

            conninfo = to_psycopg_url(resolved_url)
            pool = AsyncConnectionPool(
                conninfo=conninfo,
                min_size=settings.checkpoint_pool_min_size,
                max_size=settings.checkpoint_pool_max_size,
                open=False,
                kwargs={
                    "autocommit": True,
                    "prepare_threshold": 0,
                    "row_factory": dict_row,
                },
            )
            await pool.open(wait=True)
            saver = AsyncPostgresSaver(pool)
            await saver.setup()
            self._pool = pool
            self._saver = saver
            self._backend = "postgres"
            logger.info("checkpoint_initialized backend=postgres")
            return self._saver

    async def close(self) -> None:
        async with self._lock:
            clear_graph_cache()
            if self._pool is not None:
                await self._pool.close()
            self._pool = None
            self._saver = None
            self._backend = "uninitialized"

    async def delete_thread_checkpoints(
        self,
        thread_ids: list[str],
    ) -> None:
        saver = self._saver
        if not saver or not thread_ids:
            return
        delete = getattr(saver, "adelete_thread", None)
        if delete is None:
            return
        for thread_id in thread_ids:
            await delete(thread_id)


checkpointer_manager = CheckpointerManager()
