from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Feedback, RecommendationRecord, UserProfile, WardrobeItem
from app.domain.schemas import FeedbackCreate, ProfileCreate, WardrobeCreate


async def get_or_create_profile(
    session: AsyncSession,
    profile_id: int | None,
    payload: ProfileCreate | None = None,
) -> UserProfile:
    if profile_id is not None:
        profile = await session.get(UserProfile, profile_id)
        if profile:
            return profile
    profile = UserProfile(**(payload.model_dump() if payload else {}))
    session.add(profile)
    await session.commit()
    await session.refresh(profile)
    return profile


async def add_wardrobe_item(session: AsyncSession, payload: WardrobeCreate) -> WardrobeItem:
    item = WardrobeItem(**payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


async def list_wardrobe_items(session: AsyncSession, profile_id: int) -> list[WardrobeItem]:
    result = await session.execute(
        select(WardrobeItem).where(WardrobeItem.profile_id == profile_id)
    )
    return list(result.scalars())


async def save_recommendation(
    session: AsyncSession,
    profile_id: int,
    request: dict,
    response: dict,
    trace: dict,
) -> RecommendationRecord:
    record = RecommendationRecord(
        profile_id=profile_id,
        request_json=request,
        response_json=response,
        trace_json=trace,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


async def save_feedback(session: AsyncSession, payload: FeedbackCreate) -> Feedback:
    feedback = Feedback(**payload.model_dump())
    session.add(feedback)
    await session.commit()
    await session.refresh(feedback)
    return feedback
