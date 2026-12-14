from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ConversationMessage,
    ConversationRun,
    ConversationThread,
    ToolExecutionRecord,
)


async def create_thread(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
    title: str,
) -> ConversationThread:
    thread = ConversationThread(
        id=thread_id,
        profile_id=profile_id,
        title=title.strip()[:160] or "新的穿搭会话",
        status="active",
        current_request_json={},
        summary_json={},
    )
    session.add(thread)
    await session.commit()
    await session.refresh(thread)
    return thread


async def get_thread(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
) -> ConversationThread | None:
    return await session.scalar(
        select(ConversationThread).where(
            ConversationThread.id == thread_id,
            ConversationThread.profile_id == profile_id,
        )
    )


async def list_threads(
    session: AsyncSession,
    *,
    profile_id: int,
    limit: int = 50,
) -> list[tuple[ConversationThread, int]]:
    stmt = (
        select(
            ConversationThread,
            func.count(ConversationMessage.id),
        )
        .outerjoin(
            ConversationMessage,
            ConversationMessage.thread_id
            == ConversationThread.id,
        )
        .where(
            ConversationThread.profile_id == profile_id,
            ConversationThread.status != "deleted",
        )
        .group_by(ConversationThread.id)
        .order_by(ConversationThread.updated_at.desc())
        .limit(limit)
    )
    return [
        (row[0], int(row[1] or 0))
        for row in (await session.execute(stmt)).all()
    ]


async def list_messages(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
    limit: int = 80,
) -> list[ConversationMessage]:
    stmt = (
        select(ConversationMessage)
        .where(
            ConversationMessage.thread_id == thread_id,
            ConversationMessage.profile_id == profile_id,
        )
        .order_by(ConversationMessage.id.desc())
        .limit(limit)
    )
    rows = list((await session.execute(stmt)).scalars())
    rows.reverse()
    return rows


async def find_run_by_client_id(
    session: AsyncSession,
    *,
    thread_id: str,
    client_message_id: str,
) -> ConversationRun | None:
    return await session.scalar(
        select(ConversationRun).where(
            ConversationRun.thread_id == thread_id,
            ConversationRun.client_message_id
            == client_message_id,
        )
    )


async def get_run(
    session: AsyncSession,
    *,
    run_id: str,
    profile_id: int,
) -> ConversationRun | None:
    return await session.scalar(
        select(ConversationRun).where(
            ConversationRun.id == run_id,
            ConversationRun.profile_id == profile_id,
        )
    )


async def list_runs(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
    limit: int = 20,
) -> list[ConversationRun]:
    return list(
        (
            await session.execute(
                select(ConversationRun)
                .where(
                    ConversationRun.thread_id == thread_id,
                    ConversationRun.profile_id == profile_id,
                )
                .order_by(ConversationRun.created_at.desc())
                .limit(limit)
            )
        ).scalars()
    )


async def list_tool_executions(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
    limit: int = 100,
) -> list[ToolExecutionRecord]:
    return list(
        (
            await session.execute(
                select(ToolExecutionRecord)
                .where(
                    ToolExecutionRecord.thread_id == thread_id,
                    ToolExecutionRecord.profile_id == profile_id,
                )
                .order_by(ToolExecutionRecord.id.desc())
                .limit(limit)
            )
        ).scalars()
    )


async def claim_thread_run(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
    run_id: str,
) -> bool:
    now = datetime.now(UTC)
    result = await session.execute(
        update(ConversationThread)
        .where(
            ConversationThread.id == thread_id,
            ConversationThread.profile_id == profile_id,
            ConversationThread.active_run_id.is_(None),
        )
        .values(
            active_run_id=run_id,
            updated_at=now,
        )
    )
    return int(result.rowcount or 0) == 1


async def release_thread_run(
    session: AsyncSession,
    *,
    thread_id: str,
    profile_id: int,
    run_id: str,
) -> None:
    await session.execute(
        update(ConversationThread)
        .where(
            ConversationThread.id == thread_id,
            ConversationThread.profile_id == profile_id,
            ConversationThread.active_run_id == run_id,
        )
        .values(
            active_run_id=None,
            updated_at=datetime.now(UTC),
        )
    )


def thread_to_dict(
    thread: ConversationThread,
    *,
    message_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": thread.id,
        "title": thread.title,
        "status": thread.status,
        "active_run_id": thread.active_run_id,
        "current_request": dict(
            thread.current_request_json or {}
        ),
        "summary_version": thread.summary_version,
        "created_at": thread.created_at,
        "updated_at": thread.updated_at,
        "message_count": message_count,
    }
