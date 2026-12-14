from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.recommendation_service import recommendation_service
from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import UserProfile
from app.domain.schemas import (
    ChatRecommendationRequest,
    ChatRecommendationResponse,
)


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post(
    "/recommendation",
    response_model=ChatRecommendationResponse,
)
async def chat_recommendation(
    payload: ChatRecommendationRequest,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await recommendation_service.execute(
        payload=payload,
        current_user=current_user,
        session=session,
    )
