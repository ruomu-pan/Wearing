from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import UserProfile
from app.services.rag import seed_knowledge


router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.post("/seed")
async def seed(
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    count = await seed_knowledge(session)
    return {"message": f"知识库同步完成，处理 {count} 条知识片段"}
