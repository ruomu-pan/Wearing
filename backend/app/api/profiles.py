from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.agent.checkpoint import checkpointer_manager
from app.db.base import get_session
from app.db.models import (
    ConversationCheckpointMeta,
    ConversationMessage,
    ConversationRun,
    FavoriteOutfit,
    Feedback,
    MemoryItem,
    RecommendationRecord,
    ToolExecutionRecord,
    UsageEvent,
    UserProfile,
    WardrobeItem,
    ConversationThread,
)
from app.domain.schemas import ProfileResponse, ProfileUpdate
from app.services.profile_mapper import to_profile_response
from app.services.storage import get_storage


router = APIRouter(prefix="/profiles", tags=["profiles"])


@router.get("/me", response_model=ProfileResponse)
async def get_my_profile(current_user: UserProfile = Depends(get_current_user)):
    return to_profile_response(current_user)


@router.patch("/me", response_model=ProfileResponse)
async def update_my_profile(
    payload: ProfileUpdate,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if payload.nickname is not None:
        current_user.nickname = payload.nickname.strip() or current_user.nickname
    if payload.home_location is not None:
        current_user.home_location = payload.home_location.strip() or None
    if payload.explicit_style is not None:
        current_user.explicit_style = payload.explicit_style.strip() or None
    if payload.height_cm is not None:
        current_user.height_cm = payload.height_cm
    if payload.weight_kg is not None:
        current_user.weight_kg = payload.weight_kg
    if payload.bust_cm is not None:
        current_user.bust_cm = payload.bust_cm
    if payload.waist_cm is not None:
        current_user.waist_cm = payload.waist_cm
    if payload.hip_cm is not None:
        current_user.hip_cm = payload.hip_cm
    if payload.shoe_size is not None:
        current_user.shoe_size = payload.shoe_size
    if payload.shoe_size_system is not None:
        current_user.shoe_size_system = (
            payload.shoe_size_system.strip().upper() or "EU"
        )
    if payload.measurements_consent is not None:
        current_user.measurements_consent = payload.measurements_consent
    await session.commit()
    await session.refresh(current_user)
    return to_profile_response(current_user)


@router.delete("/me")
async def delete_my_account(
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    profile_id = current_user.id
    thread_ids = list(
        (
            await session.execute(
                select(ConversationThread.id).where(
                    ConversationThread.profile_id == profile_id
                )
            )
        ).scalars()
    )
    items = list(
        (
            await session.execute(
                select(WardrobeItem).where(WardrobeItem.profile_id == profile_id)
            )
        ).scalars()
    )
    await session.execute(
        delete(MemoryItem).where(MemoryItem.profile_id == profile_id)
    )
    await session.execute(
        delete(ToolExecutionRecord).where(
            ToolExecutionRecord.profile_id == profile_id
        )
    )
    await session.execute(
        delete(ConversationRun).where(
            ConversationRun.profile_id == profile_id
        )
    )
    await session.execute(
        delete(ConversationMessage).where(
            ConversationMessage.profile_id == profile_id
        )
    )
    await session.execute(
        delete(ConversationCheckpointMeta).where(
            ConversationCheckpointMeta.profile_id == profile_id
        )
    )
    await session.execute(
        delete(ConversationThread).where(
            ConversationThread.profile_id == profile_id
        )
    )
    await session.execute(delete(FavoriteOutfit).where(FavoriteOutfit.profile_id == profile_id))
    await session.execute(delete(Feedback).where(Feedback.profile_id == profile_id))
    await session.execute(
        delete(RecommendationRecord).where(RecommendationRecord.profile_id == profile_id)
    )
    await session.execute(delete(UsageEvent).where(UsageEvent.profile_id == profile_id))
    await session.execute(delete(WardrobeItem).where(WardrobeItem.profile_id == profile_id))
    await session.delete(current_user)
    await session.commit()
    await checkpointer_manager.delete_thread_checkpoints(
        thread_ids
    )

    storage = get_storage()
    for item in items:
        if item.image_path:
            storage.delete(item.image_path)
    return {"message": "账号及关联数据已删除", "id": profile_id}
