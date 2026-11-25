import asyncio
import mimetypes
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.base import get_session
from app.db.models import FavoriteOutfit, UserProfile, WardrobeItem
from app.domain.schemas import WardrobeCreate, WardrobeResponse
from app.domain.schemas import WardrobeItemUpdate
from app.services.image_processing import process_clothing_image
from app.services.repositories import add_wardrobe_item, list_wardrobe_items
from app.services.storage import get_storage


router = APIRouter(prefix="/wardrobe", tags=["wardrobe"])
SEASONS = ("春", "夏", "秋", "冬")


def _canonical_seasons(tags: list[str] | None) -> list[str]:
    values: set[str] = set()
    for tag in tags or []:
        text = str(tag)
        if "四季" in text:
            values.update(SEASONS)
            continue
        values.update(season for season in SEASONS if season in text)
    return [season for season in SEASONS if season in values]


async def _delete_image_if_unused(session: AsyncSession, image_path: str | None) -> None:
    if not image_path or not image_path.startswith("/uploads/"):
        return
    in_use = await session.execute(
        select(WardrobeItem.id).where(WardrobeItem.image_path == image_path).limit(1)
    )
    if in_use.first() is not None:
        return
    favorite_outfits = await session.execute(select(FavoriteOutfit.outfit_json))
    for outfit in favorite_outfits.scalars():
        if any(
            part.get("image_path") == image_path
            for part in (outfit or {}).get("parts", [])
            if isinstance(part, dict)
        ):
            return
    get_storage().delete(image_path)


@router.post("", response_model=WardrobeResponse)
async def create_item(
    payload: WardrobeCreate,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    scoped_payload = payload.model_copy(update={"profile_id": current_user.id})
    item = await add_wardrobe_item(session, scoped_payload)
    return WardrobeResponse(
        profile_id=item.profile_id,
        category=item.category,
        name=item.name,
        style_tags=item.style_tags,
        season_tags=item.season_tags,
        usage_tags=item.usage_tags,
        color=item.color,
        formality=item.formality,
        layer_role=item.layer_role,
        favorite_score=item.favorite_score,
        rain_safe=item.rain_safe,
        image_path=item.image_path,
        metadata_json=item.metadata_json,
        id=item.id,
        created_at=item.created_at,
    )


@router.get("", response_model=list[WardrobeResponse])
async def get_items(
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    items = await list_wardrobe_items(session, current_user.id)
    return [
        WardrobeResponse(
            **{
                "profile_id": item.profile_id,
                "category": item.category,
                "name": item.name,
                "style_tags": item.style_tags,
                "season_tags": item.season_tags,
                "usage_tags": item.usage_tags,
                "color": item.color,
                "formality": item.formality,
                "layer_role": item.layer_role,
                "favorite_score": item.favorite_score,
                "rain_safe": item.rain_safe,
                "image_path": item.image_path,
                "metadata_json": item.metadata_json,
                "id": item.id,
                "created_at": item.created_at,
            }
        )
        for item in items
    ]


@router.patch("/items/{item_id}", response_model=WardrobeResponse)
async def update_item(
    item_id: int,
    payload: WardrobeItemUpdate,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    from app.db.models import WardrobeItem

    item = await session.get(WardrobeItem, item_id)
    if not item or item.profile_id != current_user.id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="衣物不存在")
    if payload.name is not None:
        item.name = payload.name.strip() or item.name
    if payload.favorite_score is not None:
        item.favorite_score = payload.favorite_score
    if payload.category is not None:
        item.category = payload.category
    if payload.color is not None:
        item.color = payload.color
    if payload.style_tags is not None:
        item.style_tags = payload.style_tags
    if payload.season_tags is not None:
        item.season_tags = payload.season_tags
    if payload.usage_tags is not None:
        item.usage_tags = payload.usage_tags
    if payload.layer_role is not None:
        item.layer_role = payload.layer_role
    if payload.rain_safe is not None:
        item.rain_safe = payload.rain_safe
    await session.commit()
    await session.refresh(item)
    return WardrobeResponse(
        profile_id=item.profile_id,
        category=item.category,
        name=item.name,
        style_tags=item.style_tags,
        season_tags=item.season_tags,
        usage_tags=item.usage_tags,
        color=item.color,
        formality=item.formality,
        layer_role=item.layer_role,
        favorite_score=item.favorite_score,
        rain_safe=item.rain_safe,
        image_path=item.image_path,
        metadata_json=item.metadata_json,
        id=item.id,
        created_at=item.created_at,
    )


@router.post("/items/{item_id}/cutout", response_model=WardrobeResponse)
async def recut_item(
    item_id: int,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    from app.db.models import WardrobeItem

    item = await session.get(WardrobeItem, item_id)
    if not item or item.profile_id != current_user.id:
        raise HTTPException(status_code=404, detail="衣物不存在")
    if not item.image_path:
        raise HTTPException(status_code=422, detail="这件衣物没有原图，无法重新抠图")

    storage = get_storage()
    try:
        original_bytes = await asyncio.to_thread(storage.read, item.image_path)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="衣物原图文件不存在") from exc
    original_mime = mimetypes.guess_type(item.image_path)[0] or "image/jpeg"
    _, _, saved_image, saved_type, cutout_method = await asyncio.to_thread(
        process_clothing_image,
        original_bytes,
        original_mime,
        settings.cutout_provider,
    )
    if cutout_method == "original":
        raise HTTPException(status_code=422, detail="当前图片未能自动去除背景，请换用主体清晰的图片")

    new_image_path = await asyncio.to_thread(storage.save, saved_image, saved_type)
    old_image_path = item.image_path
    item.image_path = new_image_path
    item.metadata_json = {
        **(item.metadata_json or {}),
        "background_removed": True,
        "cutout_method": cutout_method,
    }
    try:
        await session.commit()
        await session.refresh(item)
    except Exception:
        await asyncio.to_thread(storage.delete, new_image_path)
        raise

    if old_image_path != item.image_path:
        await _delete_image_if_unused(session, old_image_path)
    return WardrobeResponse(
        profile_id=item.profile_id,
        category=item.category,
        name=item.name,
        style_tags=item.style_tags,
        season_tags=item.season_tags,
        usage_tags=item.usage_tags,
        color=item.color,
        formality=item.formality,
        layer_role=item.layer_role,
        favorite_score=item.favorite_score,
        rain_safe=item.rain_safe,
        image_path=item.image_path,
        metadata_json=item.metadata_json,
        id=item.id,
        created_at=item.created_at,
    )


@router.delete("/items/{item_id}/membership")
async def remove_from_current_category(
    item_id: int,
    season: str,
    category: str,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    item = await session.get(WardrobeItem, item_id)
    if not item or item.profile_id != current_user.id:
        raise HTTPException(status_code=404, detail="衣物不存在")

    if season not in SEASONS:
        raise HTTPException(status_code=422, detail="季节参数必须是春、夏、秋或冬")

    seasons = _canonical_seasons(item.season_tags)
    if season in seasons and len(seasons) > 1:
        item.season_tags = [value for value in seasons if value != season]
        await session.commit()
        return {
            "message": f"已从{season} / {category}移除，其他季节和分类保留",
            "deleted": False,
            "item_id": item.id,
            "season_tags": item.season_tags,
        }

    if seasons == [season]:
        image_path = item.image_path
        await session.delete(item)
        await session.commit()
        await _delete_image_if_unused(session, image_path)
        return {
            "message": f"已从{season} / {category}移除最后一项关联",
            "deleted": True,
            "item_id": item_id,
        }

    metadata = dict(item.metadata_json or {})
    hidden_seasons = set(metadata.get("hidden_seasons", []))
    hidden_seasons.add(season)
    metadata["hidden_seasons"] = sorted(hidden_seasons)
    item.metadata_json = metadata
    await session.commit()
    return {
        "message": f"已从{season} / {category}隐藏，其他季节保留",
        "deleted": False,
        "item_id": item.id,
        "hidden_seasons": metadata["hidden_seasons"],
    }


@router.delete("/items/{item_id}")
async def delete_item(
    item_id: int,
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    from app.db.models import WardrobeItem

    item = await session.get(WardrobeItem, item_id)
    if not item or item.profile_id != current_user.id:
        raise HTTPException(status_code=404, detail="衣物不存在")
    image_path = item.image_path
    await session.delete(item)
    await session.commit()

    await _delete_image_if_unused(session, image_path)
    return {"message": "衣物已删除", "id": item_id}
