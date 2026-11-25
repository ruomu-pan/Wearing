from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import FavoriteOutfit, UserProfile, WardrobeItem
from app.domain.schemas import FavoriteOutfitCreate, FavoriteOutfitResponse


router = APIRouter(prefix="/favorites", tags=["favorites"])


def _with_wardrobe_images(
    outfit: dict,
    image_by_item_id: dict[int, str | None],
) -> dict:
    result = dict(outfit)
    parts = []
    for part in outfit.get("parts", []):
        enriched = dict(part)
        if not enriched.get("image_path"):
            try:
                enriched["image_path"] = image_by_item_id.get(int(enriched.get("item_id")))
            except (TypeError, ValueError):
                enriched["image_path"] = None
        parts.append(enriched)
    result["parts"] = parts
    return result


async def _image_map(session: AsyncSession, profile_id: int) -> dict[int, str | None]:
    result = await session.execute(
        select(WardrobeItem).where(WardrobeItem.profile_id == profile_id)
    )
    return {
        item.id: item.image_path
        for item in result.scalars()
    }


@router.post("", response_model=FavoriteOutfitResponse)
async def create_favorite(
    payload: FavoriteOutfitCreate,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    outfit = _with_wardrobe_images(
        payload.outfit,
        await _image_map(session, current_user.id),
    )
    record = FavoriteOutfit(
        profile_id=current_user.id,
        outfit_id=payload.outfit_id,
        name=payload.name,
        outfit_json=outfit,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return FavoriteOutfitResponse(
        id=record.id,
        profile_id=record.profile_id,
        outfit_id=record.outfit_id,
        name=record.name,
        outfit=record.outfit_json,
        created_at=record.created_at,
    )


@router.get("", response_model=list[FavoriteOutfitResponse])
async def list_favorites(
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(FavoriteOutfit)
        .where(FavoriteOutfit.profile_id == current_user.id)
        .order_by(FavoriteOutfit.id.desc())
    )
    images = await _image_map(session, current_user.id)
    return [
        FavoriteOutfitResponse(
            id=item.id,
            profile_id=item.profile_id,
            outfit_id=item.outfit_id,
            name=item.name,
            outfit=_with_wardrobe_images(item.outfit_json, images),
            created_at=item.created_at,
        )
        for item in result.scalars()
    ]


@router.delete("/{favorite_id}")
async def delete_favorite(
    favorite_id: int,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    record = await session.get(FavoriteOutfit, favorite_id)
    if not record or record.profile_id != current_user.id:
        raise HTTPException(status_code=404, detail="收藏不存在")
    await session.delete(record)
    await session.commit()
    return {"message": "已取消收藏"}
