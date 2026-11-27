from __future__ import annotations

from typing import Any

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from sqlalchemy import select

from app.agent.context import AgentContext
from app.agent.state import AgentState
from app.db.models import WardrobeItem
from app.services.rag import RagService
from app.services.weather import get_weather


@tool
async def lookup_weather(
    location: str,
    target_date: str | None = None,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """获取指定地点的目标日期天气、体感和降水信息。"""
    weather = await get_weather(location, target_date)
    return {"status": "success", "data": weather}


@tool
async def search_wardrobe(
    category: str | None = None,
    keyword: str | None = None,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """查询当前登录用户真实存在的衣物，不能跨用户读取。"""
    if runtime is None or runtime.context is None:
        return {"status": "failed", "error": "missing_agent_context"}
    if runtime.context.session is None:
        return {"status": "failed", "error": "missing_database_session"}

    stmt = select(WardrobeItem).where(
        WardrobeItem.profile_id == runtime.context.profile_id
    )
    if category:
        stmt = stmt.where(WardrobeItem.category == category)

    items = list((await runtime.context.session.execute(stmt)).scalars())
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

    return {
        "status": "success",
        "data": [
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
    }


@tool
async def retrieve_style_guidance(
    query: str,
    preferred_styles: list[str] | None = None,
    runtime: ToolRuntime[AgentContext, AgentState] = None,
) -> dict[str, Any]:
    """检索风格、叠穿、天气和选购知识，返回可引用的知识片段。"""
    if runtime is None or runtime.context is None:
        return {"status": "failed", "error": "missing_agent_context"}
    if runtime.context.session is None:
        return {"status": "failed", "error": "missing_database_session"}

    chunks, trace = await RagService(
        runtime.context.session
    ).retrieve_with_trace(
        query=query,
        preferred_styles=set(preferred_styles or []),
        top_k=4,
    )
    return {
        "status": "success",
        "chunks": [
            {
                "chunk_id": chunk.id,
                "title": chunk.title,
                "content": chunk.content,
                "source": chunk.source,
            }
            for chunk in chunks
        ],
        "trace": trace,
    }


TOOLS = [lookup_weather, search_wardrobe, retrieve_style_guidance]
