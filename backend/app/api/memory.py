from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.memory.store import list_active_memories
from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import MemoryItem, UserProfile
from app.domain.schemas import MemoryItemResponse


router = APIRouter(prefix="/memories", tags=["memories"])


@router.get("", response_model=list[MemoryItemResponse])
async def get_memories(
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    items = await list_active_memories(
        session,
        current_user.id,
    )
    return [
        MemoryItemResponse(
            id=item.id,
            kind=item.kind,
            key=item.key,
            value=item.value_json or {},
            text=item.text,
            confidence=item.confidence,
            status=item.status,
            expires_at=item.expires_at,
            updated_at=item.updated_at,
        )
        for item in items
    ]


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: int,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    item = await session.scalar(
        select(MemoryItem).where(
            MemoryItem.id == memory_id,
            MemoryItem.profile_id == current_user.id,
            MemoryItem.status == "active",
        )
    )
    if item is None:
        raise HTTPException(
            status_code=404,
            detail="记忆不存在",
        )
    item.status = "deleted"
    await session.commit()
    return {"message": "记忆已删除", "id": memory_id}
