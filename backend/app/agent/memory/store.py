from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import MemoryItem


async def list_active_memories(
    session: AsyncSession,
    profile_id: int,
    *,
    limit: int | None = None,
) -> list[MemoryItem]:
    now = datetime.now(UTC)
    stmt = (
        select(MemoryItem)
        .where(
            MemoryItem.profile_id == profile_id,
            MemoryItem.status == "active",
            (MemoryItem.expires_at.is_(None))
            | (MemoryItem.expires_at > now),
        )
        .order_by(
            MemoryItem.confidence.desc(),
            MemoryItem.updated_at.desc(),
        )
        .limit(
            limit
            or get_settings().memory_max_items_per_profile
        )
    )
    return list((await session.execute(stmt)).scalars())


def memory_to_context(item: MemoryItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "kind": item.kind,
        "key": item.key,
        "value": item.value_json,
        "text": item.text,
        "confidence": item.confidence,
    }


async def upsert_memory(
    session: AsyncSession,
    *,
    profile_id: int,
    thread_id: str | None,
    kind: str,
    key: str,
    value_json: dict[str, Any],
    text: str,
    confidence: float = 1.0,
    source_message_id: int | None = None,
) -> MemoryItem:
    existing = await session.scalar(
        select(MemoryItem)
        .where(
            MemoryItem.profile_id == profile_id,
            MemoryItem.kind == kind,
            MemoryItem.key == key,
            MemoryItem.status == "active",
        )
        .order_by(MemoryItem.id.desc())
        .limit(1)
    )
    now = datetime.now(UTC)
    if existing is not None:
        existing.value_json = value_json
        existing.text = text
        existing.confidence = confidence
        existing.source_message_id = source_message_id
        existing.thread_id = thread_id
        existing.updated_at = now
        return existing
    item = MemoryItem(
        profile_id=profile_id,
        thread_id=thread_id,
        kind=kind,
        key=key,
        value_json=value_json,
        text=text,
        confidence=confidence,
        source_message_id=source_message_id,
        status="active",
    )
    session.add(item)
    return item


async def record_explicit_preferences(
    session: AsyncSession,
    *,
    profile_id: int,
    thread_id: str,
    parsed_request: dict[str, Any],
    source_message_id: int | None,
) -> list[MemoryItem]:
    """Persists only explicit user statements, never model guesses."""

    written: list[MemoryItem] = []
    style = parsed_request.get("style_override")
    if style:
        written.append(
            await upsert_memory(
                session,
                profile_id=profile_id,
                thread_id=thread_id,
                kind="preference",
                key="explicit_style",
                value_json={"style": style},
                text=f"用户明确偏好 {style} 风格",
                confidence=1.0,
                source_message_id=source_message_id,
            )
        )
    return written


async def delete_thread_memories(
    session: AsyncSession,
    *,
    profile_id: int,
    thread_id: str,
) -> None:
    await session.execute(
        delete(MemoryItem).where(
            MemoryItem.profile_id == profile_id,
            MemoryItem.thread_id == thread_id,
        )
    )
