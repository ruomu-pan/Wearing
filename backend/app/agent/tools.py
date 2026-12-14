from __future__ import annotations

import time
from typing import Any

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from sqlalchemy import select

from app.agent.runtime.context import AgentContext
from app.agent.state import AgentState
from app.agent.tool_runtime.registry import (
    TOOL_SPECS,
    planner_tool_names,
)
from app.db.models import (
    FavoriteOutfit,
    Feedback,
    RecommendationRecord,
    UserProfile,
    WardrobeItem,
)
from app.services.rag import RagService
from app.services.scoring import (
    is_rainy_weather,
    is_temperature_compatible,
    shoe_weather_ineligible,
)
from app.services.weather import (
    build_temperature_profile,
    get_weather,
)


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def _success(
    name: str,
    started: float,
    *,
    data: Any = None,
    chunks: list[dict[str, Any]] | None = None,
    trace: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = TOOL_SPECS[name]
    return {
        "status": "success",
        "tool": name,
        "tool_version": spec.version,
        "duration_ms": _elapsed_ms(started),
        "data": data,
        "chunks": chunks,
        "trace": trace,
        "metadata": metadata or {},
    }


def _failed(
    name: str,
    started: float,
    error_code: str,
    error: str,
    *,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = TOOL_SPECS[name]
    return {
        "status": "failed",
        "tool": name,
        "tool_version": spec.version,
        "duration_ms": _elapsed_ms(started),
        "error_code": error_code,
        "error": error,
        "metadata": metadata or {},
    }


def _runtime_parts(
    runtime: ToolRuntime[AgentContext, AgentState] | None,
):
    if runtime is None or runtime.context is None:
        return None, None
    return runtime.context, runtime.context.session


@tool
async def lookup_weather(
    location: str,
    target_date: str | None = None,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """获取指定地点的目标日期天气、体感和降水信息。"""
    started = time.perf_counter()
    try:
        weather = await get_weather(location, target_date)
        return _success(
            "lookup_weather",
            started,
            data=weather,
            metadata={"simulated": bool(weather.get("is_simulated"))},
        )
    except Exception as exc:
        return _failed(
            "lookup_weather",
            started,
            "weather_unavailable",
            str(exc),
        )


@tool
async def search_wardrobe(
    category: str | None = None,
    keyword: str | None = None,
    limit: int = 20,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """查询当前登录用户真实存在的衣物，不能跨用户读取。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None:
        return _failed(
            "search_wardrobe",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    if session is None:
        return _failed(
            "search_wardrobe",
            started,
            "missing_database_session",
            "缺少数据库会话",
        )

    limit = max(1, min(int(limit or 20), 50))
    try:
        stmt = (
            select(WardrobeItem)
            .where(WardrobeItem.profile_id == context.profile_id)
            .limit(limit * 4)
        )
        if category:
            stmt = stmt.where(WardrobeItem.category == category)
        items = list((await session.execute(stmt)).scalars())
        if keyword:
            needle = keyword.lower()
            items = [
                item
                for item in items
                if needle
                in (
                    f"{item.name} "
                    f"{' '.join(item.style_tags or [])} "
                    f"{' '.join(item.usage_tags or [])}"
                ).lower()
            ]
        items = items[:limit]
        return _success(
            "search_wardrobe",
            started,
            data=[
                {
                    "id": item.id,
                    "name": item.name,
                    "category": item.category,
                    "layer_role": item.layer_role,
                    "season_tags": item.season_tags,
                    "style_tags": item.style_tags,
                    "usage_tags": item.usage_tags,
                    "rain_safe": item.rain_safe,
                }
                for item in items
            ],
            metadata={
                "count": len(items),
                "profile_scoped": True,
            },
        )
    except Exception as exc:
        return _failed(
            "search_wardrobe",
            started,
            "database_error",
            str(exc),
        )


@tool
async def retrieve_style_guidance(
    query: str,
    preferred_styles: list[str] | None = None,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """检索风格、叠穿、天气和选购知识，返回可引用的知识片段。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None:
        return _failed(
            "retrieve_style_guidance",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    if session is None:
        return _failed(
            "retrieve_style_guidance",
            started,
            "missing_database_session",
            "缺少数据库会话",
        )
    try:
        chunks, trace = await RagService(session).retrieve_with_trace(
            query=query,
            preferred_styles=set(preferred_styles or []),
            top_k=4,
        )
        return _success(
            "retrieve_style_guidance",
            started,
            chunks=[
                {
                    "chunk_id": chunk.id,
                    "title": chunk.title,
                    "content": chunk.content,
                    "source": chunk.source,
                }
                for chunk in chunks
            ],
            trace=trace,
            metadata={
                "returned_chunk_ids": [
                    chunk.id for chunk in chunks
                ]
            },
        )
    except Exception as exc:
        return _failed(
            "retrieve_style_guidance",
            started,
            "rag_unavailable",
            str(exc),
        )


@tool
async def get_user_context(
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """读取当前用户安全画像、显式风格和反馈学习权重。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None or session is None:
        return _failed(
            "get_user_context",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    try:
        profile = await session.get(UserProfile, context.profile_id)
        if profile is None:
            return _failed(
                "get_user_context",
                started,
                "not_found",
                "用户不存在",
            )
        return _success(
            "get_user_context",
            started,
            data={
                "id": profile.id,
                "home_location": profile.home_location,
                "explicit_style": profile.explicit_style,
                "learned_style_weights": (
                    profile.learned_style_weights or {}
                ),
                "measurements_consent": bool(
                    profile.measurements_consent
                ),
            },
            metadata={
                "sensitive_measurements_included": False
            },
        )
    except Exception as exc:
        return _failed(
            "get_user_context",
            started,
            "database_error",
            str(exc),
        )


@tool
async def get_recent_feedback(
    limit: int = 5,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """读取当前用户最近反馈，理解喜欢、拒绝或重新生成的风格信号。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None or session is None:
        return _failed(
            "get_recent_feedback",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    try:
        limit = max(1, min(int(limit or 5), 20))
        rows = list(
            (
                await session.execute(
                    select(Feedback)
                    .where(Feedback.profile_id == context.profile_id)
                    .order_by(Feedback.id.desc())
                    .limit(limit)
                )
            ).scalars()
        )
        return _success(
            "get_recent_feedback",
            started,
            data=[
                {
                    "recommendation_id": item.recommendation_id,
                    "action": item.action,
                    "outfit_id": item.outfit_id,
                    "reason": item.reason,
                    "created_at": item.created_at.isoformat(),
                }
                for item in rows
            ],
            metadata={"count": len(rows)},
        )
    except Exception as exc:
        return _failed(
            "get_recent_feedback",
            started,
            "database_error",
            str(exc),
        )


@tool
async def list_favorite_outfits(
    limit: int = 5,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """列出当前用户收藏搭配的精简摘要。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None or session is None:
        return _failed(
            "list_favorite_outfits",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    try:
        limit = max(1, min(int(limit or 5), 20))
        rows = list(
            (
                await session.execute(
                    select(FavoriteOutfit)
                    .where(
                        FavoriteOutfit.profile_id
                        == context.profile_id
                    )
                    .order_by(FavoriteOutfit.id.desc())
                    .limit(limit)
                )
            ).scalars()
        )
        return _success(
            "list_favorite_outfits",
            started,
            data=[
                {
                    "id": item.id,
                    "outfit_id": item.outfit_id,
                    "name": item.name,
                    "parts": [
                        {
                            "layer": part.get("layer"),
                            "item_id": part.get("item_id"),
                            "item_name": part.get("item_name"),
                        }
                        for part in (
                            (item.outfit_json or {}).get(
                                "parts",
                                [],
                            )
                        )
                        if isinstance(part, dict)
                    ],
                }
                for item in rows
            ],
            metadata={"count": len(rows)},
        )
    except Exception as exc:
        return _failed(
            "list_favorite_outfits",
            started,
            "database_error",
            str(exc),
        )


@tool
async def get_recommendation_history(
    limit: int = 5,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """读取当前用户近期推荐任务的精简历史。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None or session is None:
        return _failed(
            "get_recommendation_history",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    try:
        limit = max(1, min(int(limit or 5), 10))
        rows = list(
            (
                await session.execute(
                    select(RecommendationRecord)
                    .where(
                        RecommendationRecord.profile_id
                        == context.profile_id
                    )
                    .order_by(RecommendationRecord.id.desc())
                    .limit(limit)
                )
            ).scalars()
        )
        return _success(
            "get_recommendation_history",
            started,
            data=[
                {
                    "id": item.id,
                    "goal": (item.request_json or {}).get("goal"),
                    "target_date": (
                        item.request_json or {}
                    ).get("target_date"),
                    "created_at": item.created_at.isoformat(),
                    "outfits": [
                        {
                            "outfit_id": outfit.get("outfit_id"),
                            "score": outfit.get("score"),
                            "item_ids": [
                                part.get("item_id")
                                for part in outfit.get(
                                    "parts",
                                    [],
                                )
                            ],
                        }
                        for outfit in (
                            (item.response_json or {}).get(
                                "outfits",
                                [],
                            )[:3]
                        )
                        if isinstance(outfit, dict)
                    ],
                }
                for item in rows
            ],
            metadata={"count": len(rows)},
        )
    except Exception as exc:
        return _failed(
            "get_recommendation_history",
            started,
            "database_error",
            str(exc),
        )


@tool
async def check_outfit_constraints(
    item_ids: list[int],
    location: str,
    required_slots: list[str] | None = None,
    target_date: str | None = None,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """校验一组当前用户衣物 ID 是否满足温度、雨天和必需层位约束。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None or session is None:
        return _failed(
            "check_outfit_constraints",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    if not item_ids or len(item_ids) > 12:
        return _failed(
            "check_outfit_constraints",
            started,
            "invalid_item_ids",
            "item_ids 必须包含 1 到 12 件衣物",
        )
    try:
        requested_ids = [int(value) for value in item_ids]
        rows = list(
            (
                await session.execute(
                    select(WardrobeItem).where(
                        WardrobeItem.profile_id
                        == context.profile_id,
                        WardrobeItem.id.in_(requested_ids),
                    )
                )
            ).scalars()
        )
        by_id = {item.id: item for item in rows}
        missing = sorted(
            set(requested_ids) - set(by_id)
        )
        if missing:
            return _failed(
                "check_outfit_constraints",
                started,
                "not_found",
                "存在不属于当前用户或不存在的衣物",
                metadata={"missing_item_ids": missing},
            )
        weather = await get_weather(location, target_date)
        temperature_profile = build_temperature_profile(
            float(weather["feels_like"]),
            feel_min=float(
                weather.get(
                    "feels_like_min",
                    weather["feels_like"],
                )
            ),
            feel_max=float(
                weather.get(
                    "feels_like_max",
                    weather["feels_like"],
                )
            ),
        )
        violations: list[str] = []
        if len(requested_ids) != len(set(requested_ids)):
            violations.append("duplicate_items")

        slots: set[str] = set()
        for item in rows:
            slot = (
                item.layer_role
                if item.category == "top"
                and item.layer_role
                in {"base", "mid", "outer"}
                else item.category
            )
            slots.add(slot)
            if not is_temperature_compatible(
                item,
                temperature_profile["allowed_seasons"],
            ):
                violations.append(
                    f"season_incompatible:{item.id}"
                )
            if shoe_weather_ineligible(item, weather):
                violations.append(
                    f"rain_unsafe:{item.id}"
                )
        required = set(
            required_slots or ["base", "bottom", "shoes"]
        )
        missing_slots = sorted(required - slots)
        violations.extend(
            f"missing_slot:{slot}" for slot in missing_slots
        )
        return _success(
            "check_outfit_constraints",
            started,
            data={
                "valid": not violations,
                "violations": violations,
                "present_slots": sorted(slots),
                "required_slots": sorted(required),
                "temperature_profile": temperature_profile,
                "rainy": is_rainy_weather(weather),
            },
            metadata={
                "item_count": len(rows),
                "profile_scoped": True,
            },
        )
    except Exception as exc:
        return _failed(
            "check_outfit_constraints",
            started,
            "constraint_check_failed",
            str(exc),
        )


@tool
async def save_outfit_to_favorites(
    outfit_id: str,
    name: str,
    outfit: dict[str, Any],
    confirmed: bool = False,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """保存用户明确确认的搭配到收藏。必须 confirmed=true。"""
    started = time.perf_counter()
    context, session = _runtime_parts(runtime)
    if context is None or session is None:
        return _failed(
            "save_outfit_to_favorites",
            started,
            "missing_agent_context",
            "缺少 Agent 运行上下文",
        )
    if not confirmed:
        return _failed(
            "save_outfit_to_favorites",
            started,
            "confirmation_required",
            "写操作必须由用户明确确认",
        )
    parts = outfit.get("parts") if isinstance(outfit, dict) else None
    if not isinstance(parts, list) or not parts:
        return _failed(
            "save_outfit_to_favorites",
            started,
            "invalid_outfit",
            "搭配缺少 parts",
        )
    try:
        item_ids = {
            int(part["item_id"])
            for part in parts
            if isinstance(part, dict)
            and str(part.get("item_id", "")).isdigit()
        }
        owned_ids = set(
            (
                await session.execute(
                    select(WardrobeItem.id).where(
                        WardrobeItem.profile_id
                        == context.profile_id,
                        WardrobeItem.id.in_(item_ids),
                    )
                )
            ).scalars()
        )
        if item_ids != owned_ids:
            return _failed(
                "save_outfit_to_favorites",
                started,
                "not_found",
                "搭配包含非当前用户衣物",
            )
        existing = await session.scalar(
            select(FavoriteOutfit).where(
                FavoriteOutfit.profile_id
                == context.profile_id,
                FavoriteOutfit.outfit_id == outfit_id,
            )
        )
        if existing is None:
            existing = FavoriteOutfit(
                profile_id=context.profile_id,
                outfit_id=outfit_id,
                name=name[:120],
                outfit_json=outfit,
            )
            session.add(existing)
            await session.commit()
            await session.refresh(existing)
        return _success(
            "save_outfit_to_favorites",
            started,
            data={
                "favorite_id": existing.id,
                "outfit_id": existing.outfit_id,
            },
            metadata={"idempotent_replay": existing.id is not None},
        )
    except Exception as exc:
        await session.rollback()
        return _failed(
            "save_outfit_to_favorites",
            started,
            "database_error",
            str(exc),
        )


ALL_TOOLS = [
    lookup_weather,
    search_wardrobe,
    retrieve_style_guidance,
    get_user_context,
    get_recent_feedback,
    list_favorite_outfits,
    get_recommendation_history,
    check_outfit_constraints,
    save_outfit_to_favorites,
]
_PLANNER_TOOL_NAMES = planner_tool_names()
TOOLS = [
    tool_item
    for tool_item in ALL_TOOLS
    if tool_item.name in _PLANNER_TOOL_NAMES
]
TOOL_NAMES = {tool_item.name for tool_item in TOOLS}
