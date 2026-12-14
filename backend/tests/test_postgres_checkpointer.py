import asyncio
import os
import unittest
import uuid
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)

from app.agent.checkpoint import CheckpointerManager
from app.agent.graph_builder import clear_graph_cache
from app.core.config import get_settings
from app.db.models import UserProfile


class CounterState(TypedDict, total=False):
    value: int


@unittest.skipUnless(
    os.environ.get("RUN_POSTGRES_CHECKPOINT_TEST") == "1",
    "PostgreSQL Checkpointer integration test is enabled in CI",
)
class PostgresCheckpointerTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_naive_timestamp_insert(self):
        settings = get_settings()
        engine = create_async_engine(settings.database_url)
        session_factory = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )
        try:
            async with session_factory() as session:
                profile = UserProfile(
                    email=f"timestamp-{uuid.uuid4().hex}@example.com",
                    nickname="timestamp-test",
                )
                session.add(profile)
                await session.commit()
                await session.delete(profile)
                await session.commit()
        finally:
            await engine.dispose()

    async def test_postgres_checkpoint_round_trip_and_thread_delete(self):
        settings = get_settings()
        self.assertTrue(
            settings.database_url.startswith("postgresql")
        )
        manager = CheckpointerManager()
        saver = await manager.initialize(settings.database_url)
        try:
            self.assertEqual(manager.backend, "postgres")
            builder = StateGraph(CounterState)
            builder.add_node(
                "increment",
                lambda state: {
                    "value": int(state.get("value", 0)) + 1
                },
            )
            builder.add_edge(START, "increment")
            builder.add_edge("increment", END)
            graph = builder.compile(checkpointer=saver)
            thread_id = f"checkpoint-test-{uuid.uuid4().hex}"
            config = {
                "configurable": {
                    "thread_id": thread_id
                }
            }
            result = await graph.ainvoke(
                {"value": 1},
                config=config,
            )
            self.assertEqual(result["value"], 2)
            snapshot = await graph.aget_state(config)
            self.assertEqual(snapshot.values["value"], 2)
            await manager.delete_thread_checkpoints([thread_id])
            after_delete = await graph.aget_state(config)
            self.assertEqual(dict(after_delete.values), {})
        finally:
            await manager.close()
            clear_graph_cache()


if __name__ == "__main__":
    unittest.main()
