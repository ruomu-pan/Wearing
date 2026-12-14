from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.checkpoint import checkpointer_manager
from app.agent.memory.store import delete_thread_memories
from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import (
    ConversationCheckpointMeta,
    ConversationMessage,
    ConversationRun,
    ConversationThread,
    ToolExecutionRecord,
    UserProfile,
)
from app.domain.schemas import (
    ConversationCreate,
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationRunResponse,
    ConversationThreadResponse,
    ConversationUpdate,
    ToolExecutionResponse,
)
from app.repositories.conversations import (
    create_thread,
    get_thread,
    list_messages,
    list_runs,
    list_threads,
    list_tool_executions,
    thread_to_dict,
)


router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post(
    "",
    response_model=ConversationThreadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ConversationCreate | None = None,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    thread = await create_thread(
        session,
        thread_id=uuid.uuid4().hex,
        profile_id=current_user.id,
        title=(payload.title if payload else None)
        or "新的穿搭会话",
    )
    return ConversationThreadResponse(
        **thread_to_dict(thread)
    )


@router.get(
    "",
    response_model=list[ConversationThreadResponse],
)
async def get_conversations(
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    rows = await list_threads(
        session,
        profile_id=current_user.id,
    )
    return [
        ConversationThreadResponse(
            **thread_to_dict(
                thread,
                message_count=message_count,
            )
        )
        for thread, message_count in rows
    ]


@router.get(
    "/{thread_id}",
    response_model=ConversationDetailResponse,
)
async def get_conversation(
    thread_id: str,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    thread = await _owned_thread(
        session,
        thread_id,
        current_user.id,
    )
    messages = await list_messages(
        session,
        thread_id=thread.id,
        profile_id=current_user.id,
        limit=200,
    )
    runs = await list_runs(
        session,
        thread_id=thread.id,
        profile_id=current_user.id,
    )
    tools = await list_tool_executions(
        session,
        thread_id=thread.id,
        profile_id=current_user.id,
    )
    return ConversationDetailResponse(
        thread=ConversationThreadResponse(
            **thread_to_dict(
                thread,
                message_count=len(messages),
            )
        ),
        messages=[
            ConversationMessageResponse(
                id=item.id,
                thread_id=item.thread_id,
                role=item.role,
                content=item.content,
                metadata=item.metadata_json or {},
                created_at=item.created_at,
            )
            for item in messages
        ],
        runs=[
            ConversationRunResponse(
                id=item.id,
                thread_id=item.thread_id,
                client_message_id=item.client_message_id,
                status=item.status,
                parsed_request=item.parsed_request_json or {},
                trace_id=item.trace_id,
                error_code=item.error_code,
                error_message=item.error_message,
                result=item.result_json,
                created_at=item.created_at,
                finished_at=item.finished_at,
            )
            for item in runs
        ],
        tool_executions=[
            ToolExecutionResponse(
                id=item.id,
                run_id=item.run_id,
                tool_name=item.tool_name,
                tool_version=item.tool_version,
                status=item.status,
                round_number=item.round_number,
                duration_ms=item.duration_ms,
                error_code=item.error_code,
                result_summary=item.result_summary_json or {},
                created_at=item.created_at,
            )
            for item in tools
        ],
    )


@router.patch(
    "/{thread_id}",
    response_model=ConversationThreadResponse,
)
async def rename_conversation(
    thread_id: str,
    payload: ConversationUpdate,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    thread = await _owned_thread(
        session,
        thread_id,
        current_user.id,
    )
    thread.title = payload.title.strip()
    thread.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(thread)
    return ConversationThreadResponse(
        **thread_to_dict(thread)
    )


@router.delete("/{thread_id}")
async def delete_conversation(
    thread_id: str,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    thread = await _owned_thread(
        session,
        thread_id,
        current_user.id,
    )
    if thread.active_run_id:
        raise HTTPException(
            status_code=409,
            detail="会话正在运行，完成后再删除",
        )
    await delete_thread_memories(
        session,
        profile_id=current_user.id,
        thread_id=thread.id,
    )
    await session.execute(
        delete(ToolExecutionRecord).where(
            ToolExecutionRecord.thread_id == thread.id,
            ToolExecutionRecord.profile_id == current_user.id,
        )
    )
    await session.execute(
        delete(ConversationRun).where(
            ConversationRun.thread_id == thread.id,
            ConversationRun.profile_id == current_user.id,
        )
    )
    await session.execute(
        delete(ConversationMessage).where(
            ConversationMessage.thread_id == thread.id,
            ConversationMessage.profile_id == current_user.id,
        )
    )
    await session.execute(
        delete(ConversationCheckpointMeta).where(
            ConversationCheckpointMeta.thread_id == thread.id,
            ConversationCheckpointMeta.profile_id
            == current_user.id,
        )
    )
    await session.delete(thread)
    await session.commit()
    await checkpointer_manager.delete_thread_checkpoints(
        [thread_id]
    )
    return {"message": "会话已删除", "id": thread_id}


async def _owned_thread(
    session: AsyncSession,
    thread_id: str,
    profile_id: int,
) -> ConversationThread:
    thread = await get_thread(
        session,
        thread_id=thread_id,
        profile_id=profile_id,
    )
    if thread is None:
        raise HTTPException(
            status_code=404,
            detail="会话不存在",
        )
    return thread
