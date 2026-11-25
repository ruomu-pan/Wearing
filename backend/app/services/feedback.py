from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Feedback, UserProfile


async def update_learned_style(
    session: AsyncSession,
    profile: UserProfile,
    reason: str | None,
) -> None:
    weights = dict(profile.learned_style_weights or {})
    mapping = {
        "简约": {"基础", "纯色", "通勤", "简约"},
        "休闲": {"休闲", "日常", "宽松"},
        "正式": {"正式", "商务", "优雅"},
        "户外": {"运动", "户外", "机能"},
    }
    text = (reason or "").lower()
    for style, keywords in mapping.items():
        if any(keyword in text for keyword in keywords):
            weights[style] = weights.get(style, 0.0) + 0.25
    profile.learned_style_weights = weights
    await session.commit()


async def has_recent_feedback(session: AsyncSession, profile_id: int) -> bool:
    result = await session.execute(
        select(Feedback.id).where(Feedback.profile_id == profile_id).limit(1)
    )
    return result.scalars().first() is not None
