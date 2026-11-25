from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import UserProfile
from app.domain.schemas import FeedbackCreate
from app.services.feedback import update_learned_style
from app.services.repositories import save_feedback


router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.post("")
async def create_feedback(
    payload: FeedbackCreate,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    scoped_payload = payload.model_copy(update={"profile_id": current_user.id})
    await save_feedback(session, scoped_payload)
    if payload.action == "liked" and not current_user.explicit_style:
        await update_learned_style(session, current_user, payload.reason)
    return {"message": "反馈已记录"}
