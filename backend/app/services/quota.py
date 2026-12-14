from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import UsageEvent


async def enforce_daily_quota(
    session: AsyncSession,
    profile_id: int,
    action: str,
) -> None:
    settings = get_settings()
    limits = {
        "upload": settings.daily_upload_limit,
        "recommendation": settings.daily_recommendation_limit,
    }
    limit = limits.get(action)
    if not limit:
        return
    since = (
        datetime.now(UTC).replace(tzinfo=None)
        - timedelta(days=1)
    )
    count = await session.scalar(
        select(func.count(UsageEvent.id)).where(
            UsageEvent.profile_id == profile_id,
            UsageEvent.action == action,
            UsageEvent.created_at >= since,
        )
    )
    if int(count or 0) >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"今日{action}次数已达上限（{limit} 次）",
        )


async def record_usage(
    session: AsyncSession,
    profile_id: int,
    action: str,
) -> None:
    session.add(UsageEvent(profile_id=profile_id, action=action))
    await session.commit()
