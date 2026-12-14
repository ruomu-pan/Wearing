from __future__ import annotations

import json
import uuid
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import RemoveMessage
from langgraph.runtime import Runtime

from app.agent.context_graph import context_agent
from app.agent.nodes.common import preferred_style_set
from app.agent.nodes.composition import compose_outfits, repair_outfits
from app.agent.nodes.explanation import explain_outfits
from app.agent.nodes.scoring import score_candidates
from app.agent.nodes.validation import (
    purchase_advice,
    route_after_validation,
    validate_constraints,
)
from app.agent.runtime.context import AgentContext
from app.agent.state import AgentState
from app.agent.state_models import AGENT_STATE_SCHEMA_VERSION, DurableAgentState
from app.core.telemetry import begin_trace, end_trace, observe_span
from app.core.config import get_settings
from app.db.models import UserProfile, WardrobeItem
from app.services.rag import RagService
from app.services.scoring import preferred_styles


def serialize_wardrobe_item(item: WardrobeItem) -> dict[str, Any]:
    """Produces the checkpoint-safe wardrobe snapshot used by graph nodes."""

    return {
        "id": getattr(item, "id", None),
        "profile_id": getattr(item, "profile_id", None),
        "category": getattr(item, "category", ""),
        "name": getattr(item, "name", ""),
        "style_tags": list(getattr(item, "style_tags", None) or []),
        "season_tags": list(getattr(item, "season_tags", None) or []),
        "usage_tags": list(getattr(item, "usage_tags", None) or []),
        "color": getattr(item, "color", "中性色"),
        "formality": getattr(item, "formality", 2),
        "layer_role": getattr(item, "layer_role", "base"),
        "favorite_score": getattr(item, "favorite_score", 3),
        "rain_safe": bool(getattr(item, "rain_safe", False)),
        "image_path": getattr(item, "image_path", None),
        "metadata_json": dict(
            getattr(item, "metadata_json", None) or {}
        ),
    }


def serialize_profile(profile: UserProfile) -> dict[str, Any]:
    """Only non-sensitive profile fields enter graph checkpoints."""

    return {
        "id": getattr(profile, "id", None),
        "explicit_style": getattr(profile, "explicit_style", None),
        "learned_style_weights": dict(
            getattr(profile, "learned_style_weights", None) or {}
        ),
        "home_location": getattr(profile, "home_location", None),
    }


async def resolve_context(
    state: AgentState,
    runtime: Runtime[AgentContext],
) -> AgentState:
    """Runs the bounded context subgraph with a fresh per-turn tool window."""

    message = HumanMessage(
        content=json.dumps(
            {
                "request": state["request"],
                "profile": state["profile"],
                "wardrobe_item_count": len(state.get("wardrobe_snapshot", [])),
                "memory_summary": state.get("memory_summary", {}),
            },
            ensure_ascii=False,
        )
    )
    subgraph_state: AgentState = {
        "messages": [message],
        "profile": state["profile"],
        "request": state["request"],
        "preferred_styles": list(state.get("preferred_styles", [])),
        "wardrobe_snapshot": state.get("wardrobe_snapshot", []),
        "tool_rounds": 0,
        "trace": state.get("trace", {}),
        "trace_id": state.get("trace_id"),
        "run_id": state.get("run_id"),
        "thread_id": state.get("thread_id"),
    }
    result = await context_agent.ainvoke(
        subgraph_state,
        context=runtime.context,
        config={"recursion_limit": 12},
    )
    return {
        "weather": result.get("weather", {}),
        "temperature_profile": result.get("temperature_profile", {}),
        "preferred_styles": list(
            result.get("preferred_styles", state.get("preferred_styles", []))
        ),
        "rag_sources": result.get("rag_sources", []),
        "rag_hits": result.get("rag_hits", []),
        "rag_trace": result.get("rag_trace", {}),
        "tool_rounds": int(result.get("tool_rounds", 0)),
        "context_messages": result.get("messages", []),
        "route": "score",
        "trace": result.get("trace", state.get("trace", {})),
    }


async def retrieve_knowledge(
    state: AgentState,
    runtime: Runtime[AgentContext],
) -> AgentState:
    if state.get("rag_sources"):
        return {
            "rag_sources": state["rag_sources"],
            "rag_hits": state.get("rag_hits", []),
            "rag_trace": state.get("rag_trace", {}),
        }
    session = runtime.context.session
    if session is None:
        return {
            "rag_sources": [],
            "rag_hits": [],
            "rag_trace": {},
        }
    query = (
        f"{state['request'].get('goal')} "
        f"{sorted(preferred_style_set(state))} "
        f"{state['temperature_profile']['label']}"
    )
    chunks, rag_trace = await RagService(session).retrieve_with_trace(
        query=query,
        preferred_styles=preferred_style_set(state),
        top_k=4,
    )
    return {
        "rag_sources": [
            {
                "chunk_id": chunk.id,
                "title": chunk.title.lstrip("# ").strip(),
                "content": chunk.content,
                "source": chunk.source,
            }
            for chunk in chunks
        ],
        "rag_hits": rag_trace.get("ranking", []),
        "rag_trace": rag_trace,
    }


def _traced_node(name: str, node, accepts_runtime: bool = False):
    if accepts_runtime:
        async def wrapped(state: AgentState, runtime: Runtime[AgentContext]):
            async with observe_span(f"node.{name}", node=name):
                return await node(state, runtime)
    else:
        async def wrapped(state: AgentState, runtime: Runtime[AgentContext]):
            async with observe_span(f"node.{name}", node=name):
                return await node(state)
    return wrapped


def build_recommendation_graph(checkpointer: Any = None):
    graph = StateGraph(AgentState, context_schema=AgentContext)
    graph.add_node(
        "resolve_context",
        _traced_node("resolve_context", resolve_context, accepts_runtime=True),
    )
    graph.add_node(
        "retrieve_knowledge",
        _traced_node("retrieve_knowledge", retrieve_knowledge, accepts_runtime=True),
    )
    graph.add_node(
        "score_candidates",
        _traced_node("score_candidates", score_candidates),
    )
    graph.add_node(
        "compose_outfits",
        _traced_node("compose_outfits", compose_outfits),
    )
    graph.add_node(
        "validate_constraints",
        _traced_node("validate_constraints", validate_constraints),
    )
    graph.add_node("repair_outfits", _traced_node("repair_outfits", repair_outfits))
    graph.add_node("purchase_advice", _traced_node("purchase_advice", purchase_advice))
    graph.add_node("explain_outfits", _traced_node("explain_outfits", explain_outfits))
    graph.set_entry_point("resolve_context")
    graph.add_edge("resolve_context", "retrieve_knowledge")
    graph.add_edge("retrieve_knowledge", "score_candidates")
    graph.add_edge("score_candidates", "compose_outfits")
    graph.add_edge("compose_outfits", "validate_constraints")
    graph.add_conditional_edges(
        "validate_constraints",
        route_after_validation,
        {
            "explain": "explain_outfits",
            "repair": "repair_outfits",
            "purchase": "purchase_advice",
        },
    )
    graph.add_edge("repair_outfits", "validate_constraints")
    graph.add_edge("explain_outfits", END)
    graph.add_edge("purchase_advice", END)
    return graph.compile(checkpointer=checkpointer)


_compiled_graphs: dict[int, Any] = {}
outfit_agent = build_recommendation_graph()


def get_recommendation_graph(checkpointer: Any = None):
    if checkpointer is None:
        return outfit_agent
    key = id(checkpointer)
    compiled = _compiled_graphs.get(key)
    if compiled is None:
        compiled = build_recommendation_graph(checkpointer=checkpointer)
        _compiled_graphs[key] = compiled
    return compiled


def clear_graph_cache() -> None:
    _compiled_graphs.clear()


def extract_tool_trace(messages: list[Any]) -> list[dict[str, Any]]:
    trace: list[dict[str, Any]] = []
    round_number = 0
    for message in messages:
        if message.__class__.__name__ != "ToolMessage":
            continue
        round_number += 1
        content = message.content
        payload: dict[str, Any] = {}
        if isinstance(content, dict):
            payload = content
        elif isinstance(content, str):
            try:
                parsed = json.loads(content)
                if isinstance(parsed, dict):
                    payload = parsed
            except json.JSONDecodeError:
                payload = {}
        message_status = str(
            getattr(message, "status", None)
            or payload.get("status")
            or "success"
        )
        trace.append(
            {
                "tool": message.name or "unknown",
                "tool_version": payload.get("tool_version", "1.0"),
                "round": round_number,
                "status": message_status,
                "duration_ms": payload.get("duration_ms"),
                "error_code": payload.get("error_code")
                or (
                    "tool_error"
                    if message_status == "error"
                    else None
                ),
                "result_summary": {
                    "has_data": payload.get("data") is not None,
                    "data_count": (
                        len(payload.get("data"))
                        if isinstance(payload.get("data"), list)
                        else None
                    ),
                    "chunk_count": len(payload.get("chunks") or []),
                },
            }
        )
    return trace


async def run_outfit_agent(
    profile: UserProfile,
    wardrobe: list[WardrobeItem],
    request: dict[str, Any],
    session,
    *,
    thread_id: str | None = None,
    run_id: str | None = None,
    checkpointer: Any = None,
    resume: bool = False,
    memory_summary: dict[str, Any] | None = None,
    dialogue_context: list[dict[str, str]] | None = None,
    context_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_run_id = run_id or uuid.uuid4().hex
    trace_id, trace_token = begin_trace()
    try:
        profile_payload = serialize_profile(profile)
        wardrobe_snapshot = [serialize_wardrobe_item(item) for item in wardrobe]
        initial_preferred_styles = (
            [request["style_override"]]
            if request.get("style_override")
            else sorted(
                preferred_styles(profile, request.get("goal") or "日常")
            )
        )
        config: dict[str, Any] = {"recursion_limit": 20}
        if checkpointer is not None and thread_id:
            config["configurable"] = {
                "thread_id": thread_id,
                "run_id": resolved_run_id,
            }
        graph = get_recommendation_graph(checkpointer)
        graph_input: AgentState | None
        if resume and checkpointer is not None and thread_id:
            graph_input = None
        else:
            pruned_messages: list[Any] = []
            if checkpointer is not None and thread_id:
                try:
                    snapshot = await graph.aget_state(
                        {
                            "configurable": {
                                "thread_id": thread_id
                            }
                        }
                    )
                    existing_messages = list(
                        snapshot.values.get("messages", [])
                    )
                    keep_existing = max(
                        2,
                        get_settings().context_recent_messages,
                    ) - 1
                    for old_message in existing_messages[
                        :-keep_existing
                    ]:
                        message_id = getattr(
                            old_message,
                            "id",
                            None,
                        )
                        if message_id:
                            pruned_messages.append(
                                RemoveMessage(id=message_id)
                            )
                except Exception:
                    pruned_messages = []
            graph_input = {
                "schema_version": AGENT_STATE_SCHEMA_VERSION,
                "run_id": resolved_run_id,
                "thread_id": thread_id,
                "messages": [
                    *pruned_messages,
                    HumanMessage(
                        content=json.dumps(
                            {
                                "request": request,
                                "profile": profile_payload,
                                "wardrobe_item_count": len(wardrobe_snapshot),
                            },
                            ensure_ascii=False,
                        )
                    )
                ],
                "context_messages": [],
                "profile": profile_payload,
                "request": request,
                "wardrobe_snapshot": wardrobe_snapshot,
                "weather": {},
                "temperature_profile": {},
                "preferred_styles": initial_preferred_styles,
                "rag_sources": [],
                "rag_hits": [],
                "rag_trace": {},
                "memory_summary": memory_summary or {},
                "dialogue_context": dialogue_context or [],
                "context_manifest": context_manifest or {},
                "candidate_details": {},
                "outfits": [],
                "purchase_suggestions": [],
                "constraint_violations": [],
                "attempted_signatures": [],
                "tool_trace": [],
                "tool_rounds": 0,
                "repair_rounds": 0,
                "route": "gather_context",
                "llm_used": False,
                "trace_id": trace_id,
                "trace": {
                    "trace_id": trace_id,
                    "run_id": resolved_run_id,
                    "thread_id": thread_id,
                },
            }
        result = await graph.ainvoke(
            graph_input,
            context=AgentContext(
                session=session,
                profile_id=profile.id,
                thread_id=thread_id,
                run_id=resolved_run_id,
            ),
            config=config,
        )
    finally:
        spans = end_trace(trace_token)

    tool_trace = extract_tool_trace(result.get("context_messages", []))
    trace_payload = {
        **result.get("trace", {}),
        "spans": spans,
        "run_id": resolved_run_id,
        "thread_id": thread_id,
        "checkpointed": bool(checkpointer is not None and thread_id),
        "state_schema_version": AGENT_STATE_SCHEMA_VERSION,
    }
    result["trace"] = _validate_checkpoint_subset(
        {**result, "trace": trace_payload}
    )
    result["trace_id"] = trace_id
    result["run_id"] = resolved_run_id
    result["thread_id"] = thread_id
    result["tool_trace"] = tool_trace
    return result


def _validate_checkpoint_subset(state: dict[str, Any]) -> dict[str, Any]:
    """Validates durable fields without affecting LangChain message objects."""

    durable_fields = DurableAgentState.model_fields
    payload = {
        key: value
        for key, value in state.items()
        if key in durable_fields
        and key not in {"request", "weather", "temperature_profile"}
    }
    DurableAgentState.model_validate(payload)
    return state.get("trace", {})
