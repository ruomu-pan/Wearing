from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime

from app.agent.context import AgentContext
from app.agent.state import AgentState
from app.agent.tool_runtime.registry import planner_tool_schemas
from app.agent.tools import TOOLS
from app.core.config import get_settings
from app.core.telemetry import observe_span
from app.services.llm import LLMService
from app.services.rag import RagService
from app.services.scoring import preferred_styles
from app.services.weather import build_temperature_profile, get_weather


logger = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 3
TOOL_NAMES = {tool.name for tool in TOOLS}
tool_node = ToolNode(TOOLS)


def _tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "args": args,
        "id": f"call-{uuid.uuid4().hex}",
        "type": "tool_call",
    }


def _fallback_tool_calls(
    completed_tools: set[str],
    request: dict[str, Any],
    state: AgentState,
) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    if "lookup_weather" not in completed_tools:
        calls.append(
            _tool_call(
                "lookup_weather",
                {
                    "location": request["location"],
                    "target_date": request.get("target_date"),
                },
            )
        )
    if "retrieve_style_guidance" not in completed_tools:
        calls.append(
            _tool_call(
                "retrieve_style_guidance",
                {
                    "query": (
                        f"{request.get('goal', '日常')} "
                        f"{state.get('preferred_styles', set())}"
                    ),
                    "preferred_styles": sorted(
                        state.get("preferred_styles", set())
                    ),
                },
            )
        )
    return calls


async def plan_next_tools(state: AgentState) -> AgentState:
    settings = get_settings()
    rounds = int(state.get("tool_rounds", 0))
    request = state["request"]

    if rounds >= MAX_TOOL_ROUNDS:
        return {
            "messages": [AIMessage(content="工具调用达到上限，使用现有上下文。")],
            "route": "finalize_context",
            "trace": {
                **state.get("trace", {}),
                "tool_loop_stopped": "max_rounds",
            },
        }

    tool_output_limit = get_settings().context_tool_output_max_chars
    tool_history = [
        {
            "tool": message.name or "unknown",
            "content": str(message.content)[:tool_output_limit],
        }
        for message in state.get("messages", [])
        if isinstance(message, ToolMessage)
    ][-6:]
    completed_tools = {item["tool"] for item in tool_history}

    if not settings.llm_enabled:
        fallback_calls = _fallback_tool_calls(
            completed_tools,
            request,
            state,
        )
        message = AIMessage(content="", tool_calls=fallback_calls)
        return {
            "messages": [message],
            "tool_rounds": rounds + 1,
            "route": "tools" if message.tool_calls else "finalize_context",
            "trace": {
                **state.get("trace", {}),
                "tool_round": rounds + 1,
                "planner_mode": "deterministic_fallback",
                "planner_tool_calls": [
                    call["name"] for call in message.tool_calls
                ],
            },
        }
    payload = {
        "request": request,
        "profile": state.get("profile", {}),
        "wardrobe_item_count": len(
            state.get("wardrobe_snapshot")
            or state.get("wardrobe_objects", [])
        ),
        "tool_round": rounds + 1,
        "remaining_rounds": MAX_TOOL_ROUNDS - rounds,
        "tool_history": tool_history,
        "available_tools": planner_tool_schemas(),
    }
    system = (
        "你是穿搭推荐的上下文规划 Agent。只决定下一步需要调用的工具，"
        "不要生成推荐结果，也不要修改用户数据。必须至少获取目标日期天气和风格知识；"
        "衣橱对象已随状态提供，除非需要按类别或关键词缩小范围，否则不要重复查询。"
        "只有在用户追问历史、偏好、收藏或需要检查候选约束时才调用对应只读工具。"
        "只输出 JSON：{\"actions\":[{\"name\":\"工具名\",\"args\":{...}}]}。"
        "如果现有信息已足够，返回 {\"actions\":[]}。"
        f"本轮最多调用 2 个工具，绝不能超过 {MAX_TOOL_ROUNDS - rounds} 轮。"
    )

    try:
        response = await LLMService().complete_json(
            system,
            json.dumps(payload, ensure_ascii=False, default=str),
        )
        actions = response.get("actions") or []
        calls = []
        for action in actions[:2]:
            if not isinstance(action, dict):
                continue
            name = str(action.get("name") or "")
            args = action.get("args") or {}
            if name in TOOL_NAMES and isinstance(args, dict):
                calls.append(_tool_call(name, args))
        message = AIMessage(content="", tool_calls=calls)
        error = None
    except Exception as exc:
        logger.warning("tool planner failed: %s", exc)
        fallback_calls = _fallback_tool_calls(
            completed_tools,
            request,
            state,
        )
        message = AIMessage(
            content="",
            tool_calls=fallback_calls,
        )
        error = str(exc)

    return {
        "messages": [message],
        "tool_rounds": rounds + 1,
        "route": "tools" if message.tool_calls else "finalize_context",
        "trace": {
            **state.get("trace", {}),
            "tool_round": rounds + 1,
            "planner_error": error,
            "planner_tool_calls": [
                call["name"] for call in message.tool_calls
            ],
        },
    }


def route_after_planner(state: AgentState) -> str:
    rounds = int(state.get("tool_rounds", 0))
    messages = state.get("messages", [])
    last = messages[-1] if messages else None
    if (
        isinstance(last, AIMessage)
        and bool(last.tool_calls)
        and rounds < MAX_TOOL_ROUNDS
    ):
        return "tools"
    return "finalize_context"


def _parse_tool_message(message: ToolMessage) -> dict[str, Any] | None:
    content = message.content
    if isinstance(content, dict):
        return content
    if isinstance(content, list):
        content = "".join(
            item.get("text", "") if isinstance(item, dict) else str(item)
            for item in content
        )
    try:
        parsed = json.loads(str(content))
        return parsed if isinstance(parsed, dict) else None
    except (TypeError, json.JSONDecodeError):
        return None


async def finalize_context(
    state: AgentState,
    runtime: Runtime[AgentContext] | None = None,
) -> AgentState:
    request = state["request"]
    weather: dict[str, Any] | None = None
    rag_sources: list[dict[str, Any]] = []
    rag_hits: list[dict[str, Any]] = []
    rag_trace: dict[str, Any] = {}
    wardrobe_search: list[dict[str, Any]] = []

    for message in state.get("messages", []):
        if not isinstance(message, ToolMessage):
            continue
        payload = _parse_tool_message(message)
        if not payload or payload.get("status") != "success":
            continue
        if message.name == "lookup_weather":
            data = payload.get("data")
            if isinstance(data, dict):
                weather = data
        elif message.name == "retrieve_style_guidance":
            rag_sources = [
                item
                for item in payload.get("chunks", [])
                if isinstance(item, dict)
            ]
            rag_trace = payload.get("trace") or {}
            rag_hits = rag_trace.get("ranking", [])
        elif message.name == "search_wardrobe":
            wardrobe_search = [
                item
                for item in payload.get("data", [])
                if isinstance(item, dict)
            ]

    if weather is None:
        weather = await get_weather(
            request["location"],
            request.get("target_date"),
        )

    profile = state.get("profile") or {}
    goal = request.get("goal") or "日常"
    preferred = (
        [request["style_override"]]
        if request.get("style_override")
        else sorted(preferred_styles(profile, goal))
    )

    session = (
        runtime.context.session
        if runtime is not None and runtime.context is not None
        else state.get("session")
    )
    if not rag_sources and session is not None:
        query = f"{goal} {sorted(preferred)} {weather['feels_like']}"
        chunks, rag_trace = await RagService(
            session
        ).retrieve_with_trace(
            query=query,
            preferred_styles=set(preferred),
            top_k=4,
        )
        rag_sources = [
            {
                "chunk_id": chunk.id,
                "title": chunk.title.lstrip("# ").strip(),
                "content": chunk.content,
                "source": chunk.source,
            }
            for chunk in chunks
        ]
        rag_hits = rag_trace.get("ranking", [])

    temperature_profile = build_temperature_profile(
        float(weather["feels_like"]),
        feel_min=float(
            weather.get("feels_like_min", weather["feels_like"])
        ),
        feel_max=float(
            weather.get("feels_like_max", weather["feels_like"])
        ),
    )
    return {
        "weather": weather,
        "temperature_profile": temperature_profile,
        "preferred_styles": preferred,
        "rag_sources": rag_sources,
        "rag_hits": rag_hits,
        "rag_trace": rag_trace,
        "tool_wardrobe": wardrobe_search,
        "route": "score",
        "llm_used": False,
        "trace": {
            **state.get("trace", {}),
            "stage": "context_ready",
            "route": "score",
            "tool_rounds": state.get("tool_rounds", 0),
        },
    }


def _context_node(name: str, node, accepts_runtime: bool = False):
    if accepts_runtime:
        async def wrapped(state: AgentState, runtime: Runtime[AgentContext]):
            async with observe_span(
                f"context.{name}",
                graph="context",
            ):
                return await node(state, runtime)
    else:
        async def wrapped(state: AgentState, runtime: Runtime[AgentContext]):
            async with observe_span(
                f"context.{name}",
                graph="context",
            ):
                return await node(state)
    return wrapped


def build_context_graph():
    builder = StateGraph(AgentState, context_schema=AgentContext)
    builder.add_node(
        "planner",
        _context_node("planner", plan_next_tools),
    )
    builder.add_node("tools", tool_node)
    builder.add_node(
        "finalize_context",
        _context_node(
            "finalize_context",
            finalize_context,
            accepts_runtime=True,
        ),
    )
    builder.add_edge(START, "planner")
    builder.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "tools": "tools",
            "finalize_context": "finalize_context",
        },
    )
    builder.add_edge("tools", "planner")
    builder.add_edge("finalize_context", END)
    return builder.compile()


context_agent = build_context_graph()
