from __future__ import annotations

import asyncio
from io import BytesIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.db.base import get_session
from app.db.models import UserProfile
from app.domain.schemas import ClothingVisionResult, WardrobeCreate, WardrobeResponse
from app.services.llm import LLMService
from app.services.image_processing import process_clothing_image
from app.services.repositories import add_wardrobe_item
from app.services.quota import enforce_daily_quota, record_usage
from app.services.storage import get_storage


router = APIRouter(prefix="/upload", tags=["upload"])
settings = get_settings()

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_CATEGORIES = {"top", "bottom", "shoes", "accessory"}
ALLOWED_LAYERS = {"base", "mid", "outer", "bottom", "shoes", "accessory"}


def _normalize_category(result: ClothingVisionResult) -> str:
    if result.category in ALLOWED_CATEGORIES:
        return result.category
    text = f"{result.category} {result.name} {result.description}".lower()
    if any(token in text for token in ("裤", "裙", "jeans", "pants", "trousers", "skirt")):
        return "bottom"
    if any(token in text for token in ("鞋", "靴", "sneaker", "shoe", "boot")):
        return "shoes"
    if any(token in text for token in ("项链", "帽", "围巾", "眼镜", "watch", "scarf", "bag")):
        return "accessory"
    return "top"


def _normalize_layer(result: ClothingVisionResult, category: str) -> str:
    if category in {"bottom", "shoes", "accessory"}:
        return category
    if result.layer_role in {"base", "mid", "outer"}:
        return result.layer_role
    return "base"


def _validate_image(data: bytes) -> None:
    if not data:
        raise HTTPException(status_code=400, detail="图片为空")
    try:
        with Image.open(BytesIO(data)) as image:
            image.verify()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="文件不是有效图片") from exc


@router.post("", response_model=WardrobeResponse)
async def upload_clothing(
    file: UploadFile = File(...),
    current_user: UserProfile = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="仅支持 JPEG、PNG、WebP 图片")
    await enforce_daily_quota(session, current_user.id, "upload")

    raw = await file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="图片超过 10MB 限制")
    _validate_image(raw)

    model_image, model_type, saved_image, saved_type, cutout_method = await asyncio.to_thread(
        process_clothing_image,
        raw,
        content_type,
        settings.cutout_provider,
    )
    background_removed = cutout_method != "original"

    try:
        raw_result = await LLMService().analyze_clothing_image(model_image, model_type)
        result = ClothingVisionResult(**raw_result)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"衣物识别失败: {exc}") from exc

    category = _normalize_category(result)
    layer_role = _normalize_layer(result, category)
    storage = get_storage()
    image_path = await asyncio.to_thread(storage.save, saved_image, saved_type)

    try:
        item = await add_wardrobe_item(
            session,
            WardrobeCreate(
                profile_id=current_user.id,
                category=category,
                name=result.name or "未命名衣物",
                style_tags=result.style_tags,
                season_tags=result.season_tags,
                usage_tags=result.usage_tags,
                color=result.color,
                formality=result.formality,
                layer_role=layer_role,
                favorite_score=3,
                rain_safe=result.rain_safe if category == "shoes" else False,
                image_path=image_path,
                metadata_json={
                    "description": result.description,
                    "vision_confidence": result.confidence,
                    "background_removed": background_removed,
                    "cutout_method": cutout_method,
                    "source": "vision_upload",
                },
            ),
        )
    except Exception:
        await asyncio.to_thread(storage.delete, image_path)
        raise
    await record_usage(session, current_user.id, "upload")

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
