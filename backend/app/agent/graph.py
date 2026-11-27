from __future__ import annotations

import json
import uuid
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph

from app.agent.context import AgentContext
from app.agent.context_graph import context_agent
from app.agent.state import AgentState
from app.db.models import UserProfile, WardrobeItem
from app.domain.schemas import CandidateDetail
from app.services.body_profile import build_purchase_suggestions
from app.services.layering import LAYER_ORDER, assign_item_layers, layer_slots
from app.services.llm import LLMService
from app.services.rag import RagService
from app.services.scoring import (
    color_harmony_score,
    is_temperature_compatible,
    preferred_styles,
    score_item,
    shoe_weather_ineligible,
)
from app.services.weather import build_temperature_profile, get_weather


async def load_context(state: AgentState) -> AgentState:
    request = state["request"]
    weather = await get_weather(request["location"], request.get("target_date"))
    profile_data = state.get("profile_object") or state["profile"]
    goal = request.get("goal") or "日常"
    preferred = (
        {request["style_override"]}
        if request.get("style_override")
        else preferred_styles(profile_data, goal)
    )
    return {
        "weather": weather,
        "temperature_profile": build_temperature_profile(
            float(weather["feels_like"]),
            feel_min=float(weather.get("feels_like_min", weather["feels_like"])),
            feel_max=float(weather.get("feels_like_max", weather["feels_like"])),
        ),
        "preferred_styles": preferred,
        "llm_used": False,
        "trace": {"trace_id": state.get("trace_id"), "stage": "context_loaded"},
    }


async def retrieve_knowledge(state: AgentState) -> AgentState:
    if state.get("rag_sources"):
        return {
            "rag_sources": state["rag_sources"],
            "rag_hits": state.get("rag_hits", []),
            "rag_trace": state.get("rag_trace", {}),
        }

    session = state.get("session")
    query = f"{state['request'].get('goal')} {sorted(state['preferred_styles'])} {state['temperature_profile']['label']}"
    if session is not None:
        chunks, rag_trace = await RagService(session).retrieve_with_trace(
            query=query,
            preferred_styles=state["preferred_styles"],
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
    else:
        rag_sources = []
        rag_hits = []
        rag_trace = {}
    return {
        "rag_sources": rag_sources,
        "rag_hits": rag_hits,
        "rag_trace": rag_trace,
    }


async def score_candidates(state: AgentState) -> AgentState:
    request = state["request"]
    goal = request.get("goal") or "日常"
    profile = state.get("profile_object") or state["profile"]
    temperature_profile = state["temperature_profile"]
    allowed_seasons = temperature_profile["allowed_seasons"]
    use_favorites = not state["profile"].get("explicit_style")
    excluded_item_ids = set(state["request"].get("exclude_item_ids", []))
    weather_ineligible_ids: set[int] = set()

    by_category: dict[str, list[dict[str, Any]]] = {
        "base": [],
        "mid": [],
        "outer": [],
        "bottom": [],
        "shoes": [],
        "accessory": [],
    }
    wardrobe: list[WardrobeItem] = state.get("wardrobe_objects", [])
    for item in wardrobe:
        if item.category == "top" and item.layer_role in {"base", "mid", "outer"}:
            slot = item.layer_role
        else:
            slot = item.category
        if slot not in by_category:
            continue
        compatible = is_temperature_compatible(item, allowed_seasons)
        detail = score_item(
            item,
            allowed_seasons=allowed_seasons,
            goal=goal,
            preferred=state["preferred_styles"],
            weather=state["weather"],
            favorite_bonus=(
                max(0, int(item.favorite_score or 3) - 3) * 0.8
                if use_favorites
                else 0.0
            ),
        )
        candidate = {
            **detail.model_dump(),
            "compatible": compatible,
            "layer_role": item.layer_role,
            "color": item.color,
            "formality": item.formality,
            "image_path": item.image_path,
            "rain_safe": item.rain_safe,
            "style_tags": item.style_tags,
        }
        if not compatible:
            candidate["score"] = 0.0
            candidate["excluded"] = True
            candidate["hard_ineligible"] = True
            candidate["reasons"] = ["季节与当前温度不匹配，硬约束过滤"]
        elif item.id in excluded_item_ids:
            candidate["score"] = 0.0
            candidate["excluded"] = True
            candidate["reasons"] = ["用户明确排除这件衣物"]
        elif shoe_weather_ineligible(item, state["weather"]):
            candidate["score"] = 0.0
            candidate["excluded"] = True
            candidate["weather_ineligible"] = True
            candidate["reasons"] = ["雨天规则：未标记防水的鞋履不参与本次推荐"]
            weather_ineligible_ids.add(item.id)
        by_category[slot].append(candidate)

    for category in by_category:
        by_category[category].sort(key=lambda value: value["score"], reverse=True)

    return {
        "candidate_details": by_category,
        "trace": {
            **state.get("trace", {}),
            "stage": "candidates_scored",
            "candidate_counts": {key: len(value) for key, value in by_category.items()},
            "excluded_item_ids": sorted(excluded_item_ids),
            "weather_ineligible_item_ids": sorted(weather_ineligible_ids),
        },
    }


def _pick_candidate(
    candidates: list[dict[str, Any]],
    k: int,
    outfit_index: int,
) -> dict[str, Any] | None:
    usable = [
        candidate
        for candidate in candidates[:k]
        if not candidate.get("excluded") and candidate.get("score", 0) > 0
    ]
    if not usable:
        return None
    return usable[outfit_index % len(usable)]


def _has_usable_candidate(candidates: list[dict[str, Any]]) -> bool:
    return any(
        not candidate.get("excluded") and candidate.get("score", 0) > 0
        for candidate in candidates
    )


async def compose_outfits(state: AgentState) -> AgentState:
    request = state["request"]
    profile = state.get("profile_object") or state["profile"]
    top_k = request.get("top_k", 5)
    max_outfits = request.get("max_outfits", 3)
    repair_round = int(state.get("repair_rounds", 0))
    candidate_window = min(10, top_k + repair_round * 2)
    candidate_offset = repair_round * max_outfits
    attempted_signatures = set(state.get("attempted_signatures", []))
    temperature_profile = state["temperature_profile"]
    slots = layer_slots(temperature_profile)
    required_slots = set(request.get("required_slots", []))
    required_order = [
        slot
        for slot in LAYER_ORDER
        if slot in required_slots and slot != "accessory" and slot not in slots
    ]
    slots = [
        slot
        for slot in LAYER_ORDER
        if slot in set(slots) | set(required_order) and slot != "accessory"
    ]
    candidates = state["candidate_details"]

    outfits: list[dict[str, Any]] = []
    used_ids: set[int] = set()
    seen_signatures: set[tuple[tuple[str, int], ...]] = set()
    missing_categories: list[str] = []

    for slot in slots:
        if slot != "accessory" and not _has_usable_candidate(candidates.get(slot, [])):
            missing_categories.append(slot)

    for index in range(max_outfits):
        parts: list[dict[str, Any]] = []
        outfit_score = 0.0
        selected_items: list[dict[str, Any]] = []
        for slot in slots:
            selected = _pick_candidate(
                candidates.get(slot, []),
                candidate_window,
                candidate_offset + index,
            )
            if selected is None:
                continue
            used_ids.add(selected["item_id"])
            outfit_score += selected["score"]
            selected_items.append(selected)
            parts.append(
                {
                    "layer": slot,
                    "item_id": selected["item_id"],
                    "item_name": selected["name"],
                    "reasons": selected["reasons"],
                    "image_path": selected.get("image_path"),
                    "color": selected.get("color"),
                    "style_tags": selected.get("style_tags", []),
                }
            )
        if parts:
            harmony = color_harmony_score(
                [item.get("color") or "" for item in selected_items]
            )
            outfit_score += harmony
            signature = tuple(
                sorted((part["layer"], part["item_id"]) for part in parts)
            )
            signature_key = json.dumps(signature, ensure_ascii=False)
            if (
                signature in seen_signatures
                or signature_key in attempted_signatures
            ):
                continue
            seen_signatures.add(signature)
            outfits.append(
                {
                    "outfit_id": f"outfit-{index + 1}",
                    "parts": parts,
                    "score": round(outfit_score, 2),
                    "score_breakdown": {
                        "candidate_score": round(outfit_score - harmony, 2),
                        "color_harmony": harmony,
                    },
                }
            )

    suggestions = build_purchase_suggestions(
        missing_categories=sorted(set(missing_categories)),
        profile=profile,
        preferred_styles=state["preferred_styles"],
        weather=state["weather"],
        temperature_profile=temperature_profile,
        wardrobe_styles={
            tag
            for item in state.get("wardrobe_objects", [])
            for tag in (item.style_tags or [])
        },
        wardrobe_colors={
            item.color
            for item in state.get("wardrobe_objects", [])
            if item.color
        },
    )
    return {
        "outfits": outfits,
        "purchase_suggestions": suggestions,
        "trace": {
            **state.get("trace", {}),
            "stage": "outfits_composed",
            "outfit_count": len(outfits),
            "used_item_ids": sorted(used_ids),
            "missing_categories": sorted(set(missing_categories)),
            "repair_round": repair_round,
            "candidate_window": candidate_window,
        },
    }


async def repair_outfits(state: AgentState) -> AgentState:
    repair_round = min(int(state.get("repair_rounds", 0)) + 1, 2)
    repaired_state: AgentState = {
        **state,
        "repair_rounds": repair_round,
        "outfits": [],
        "route": "repair",
        "trace": {
            **state.get("trace", {}),
            "stage": "repairing",
            "route": "repair",
            "repair_round": repair_round,
        },
    }
    result = await compose_outfits(repaired_state)
    return {
        **result,
        "repair_rounds": repair_round,
        "route": "repair",
        "trace": {
            **result.get("trace", {}),
            "repair_round": repair_round,
        },
    }


async def validate_constraints(state: AgentState) -> AgentState:
    candidates = state["candidate_details"]
    usable_slots = {
        slot
        for slot in ("base", "mid", "outer", "bottom", "shoes")
        if _has_usable_candidate(candidates.get(slot, []))
    }
    mandatory = {"base", "bottom", "shoes"} | set(
        state["temperature_profile"].get("layers", [])
    ) | set(state["request"].get("required_slots", []))
    required_slots = mandatory & usable_slots
    excluded_ids = set(state["request"].get("exclude_item_ids", []))
    weather = state["weather"]
    rainy = bool(weather.get("is_rainy")) or weather.get("condition") in {"雨", "雪"}
    shoe_is_safe = {
        candidate["item_id"]: bool(candidate.get("rain_safe", True))
        for candidate in candidates.get("shoes", [])
    }

    validated: list[dict[str, Any]] = []
    violations: list[str] = []
    attempted_signatures = set(state.get("attempted_signatures", []))
    for outfit in state.get("outfits", []):
        item_ids = [part["item_id"] for part in outfit.get("parts", [])]
        layers = {part["layer"] for part in outfit.get("parts", [])}
        signature = tuple(
            sorted(
                (part["layer"], part["item_id"])
                for part in outfit.get("parts", [])
            )
        )
        attempted_signatures.add(json.dumps(signature, ensure_ascii=False))
        problems: list[str] = []
        if len(item_ids) != len(set(item_ids)):
            problems.append("duplicate_items")
        if excluded_ids & set(item_ids):
            problems.append("contains_excluded_items")
        missing = sorted(required_slots - layers)
        if missing:
            problems.append(f"missing_required_slots:{','.join(missing)}")
        if rainy and "shoes" in layers:
            shoe_id = next(
                part["item_id"] for part in outfit["parts"] if part["layer"] == "shoes"
            )
            if not shoe_is_safe.get(shoe_id, False):
                problems.append("rain_unsafe_shoes")
        if problems:
            violations.append(f"{outfit['outfit_id']}:{','.join(problems)}")
        else:
            validated.append(outfit)
    return {
        "outfits": validated,
        "constraint_violations": violations,
        "attempted_signatures": sorted(attempted_signatures),
        "trace": {
            **state.get("trace", {}),
            "stage": "constraints_validated",
            "constraint_violations": violations,
            "validated_outfit_count": len(validated),
            "attempted_signature_count": len(attempted_signatures),
        },
    }


def route_after_validation(state: AgentState) -> str:
    if state.get("outfits"):
        return "explain"
    if (
        state.get("constraint_violations")
        and int(state.get("repair_rounds", 0)) < 2
    ):
        return "repair"
    return "purchase"


async def purchase_advice(state: AgentState) -> AgentState:
    return {
        "outfits": [],
        "route": "purchase",
        "trace": {
            **state.get("trace", {}),
            "stage": "purchase_advice",
            "route": "purchase",
            "reason": "no_valid_outfits",
        },
    }


def _fallback_explanations(
    outfits: list[dict[str, Any]],
    temperature_profile: dict[str, Any],
    tips: list[str] | None = None,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for outfit in outfits:
        parts_text = "、".join(part["item_name"] for part in outfit["parts"])
        explanation = (
            f"当前为{temperature_profile['label']}天气，建议搭配：{parts_text}。"
            "这是由规则生成的候选方案，可按场景和个人偏好进一步调整。"
        )
        if tips:
            explanation += " " + " ".join(tips)
        result.append(
            {
                **outfit,
                "explanation": explanation,
                "is_fallback": True,
                "citations": [],
            }
        )
    return result


async def explain_outfits(state: AgentState) -> AgentState:
    outfits = state.get("outfits", [])
    if not outfits:
        return {"outfits": [], "llm_used": False}

    profile = state["profile"]
    candidate_dump = {
        category: values[: state["request"].get("top_k", 5)]
        for category, values in state["candidate_details"].items()
    }
    rag_text = "\n".join(
        (
            f"- chunk_id={source.get('chunk_id')}, "
            f"title={source['title']}: {source['content'][:500]}"
        )
        for source in state.get("rag_sources", [])
    )
    system = (
        "你是专业穿搭顾问。只解释已给出的候选，不编造候选或分数。"
        "面向用户使用中文衣物名称和‘内搭/中层/外套/下装/鞋履’等友好标签；"
        "禁止在解释中输出 item_id、outfit_id、mid/base 等内部字段。"
        "每套解释只能引用 rag_knowledge 中出现的 chunk_id；没有依据时 citations 返回空数组。"
        "输出严格 JSON：{\"outfits\":[{\"outfit_id\":\"outfit-1\","
        "\"explanation\":\"...\",\"citations\":[{\"chunk_id\":1,\"claim\":\"...\"}]}]}。"
    )
    user = json.dumps(
        {
            "goal": state["request"].get("goal"),
            "preferred_styles": sorted(state["preferred_styles"]),
            "temperature_profile": state["temperature_profile"],
            "weather": state["weather"],
            "rag_knowledge": rag_text,
            "outfits": outfits,
            "candidates": candidate_dump,
            "explicit_style": profile.get("explicit_style"),
            "instruction": (
                "为每个 outfit 生成自然中文 explanation，说明场景、风格、温度和叠穿关系；"
                "只使用提供的 RAG 知识作为可引用依据；citations 只能使用提供的 chunk_id。"
                "不要提及 item_id、分数、mid/base 等内部字段，也不要提及幸运色或星座。"
            ),
        },
        ensure_ascii=False,
        default=str,
    )
    try:
        data = await LLMService().complete_json(system, user)
        explanations = data.get("outfits", [])
        fallback_by_id = {
            item["outfit_id"]: item["explanation"]
            for item in _fallback_explanations(
                outfits,
                state["temperature_profile"],
                state["weather"].get("tips", []),
            )
        }
        sources_by_id = {
            int(source["chunk_id"]): source
            for source in state.get("rag_sources", [])
            if source.get("chunk_id") is not None
        }
        used_llm = False
        for outfit in outfits:
            match = next(
                (item for item in explanations if item.get("outfit_id") == outfit["outfit_id"]),
                None,
            )
            explanation = match.get("explanation") if isinstance(match, dict) else None
            if isinstance(explanation, str) and explanation.strip():
                citations = []
                for citation in (
                    match.get("citations", [])
                    if isinstance(match, dict)
                    else []
                ):
                    try:
                        chunk_id = int(citation.get("chunk_id"))
                    except (TypeError, ValueError, AttributeError):
                        continue
                    source = sources_by_id.get(chunk_id)
                    if source is None:
                        continue
                    citations.append(
                        {
                            "chunk_id": chunk_id,
                            "title": source["title"],
                            "claim": str(citation.get("claim") or "").strip(),
                            "source": source.get("source"),
                        }
                    )
                outfit["explanation"] = explanation.strip()
                outfit["is_fallback"] = False
                outfit["citations"] = citations
                used_llm = True
            else:
                outfit["explanation"] = fallback_by_id[outfit["outfit_id"]]
                outfit["is_fallback"] = True
                outfit["citations"] = []
        return {"outfits": outfits, "llm_used": used_llm}
    except Exception:
        return {
            "outfits": _fallback_explanations(
                outfits,
                state["temperature_profile"],
                state["weather"].get("tips", []),
            ),
            "llm_used": False,
        }


def build_graph():
    graph = StateGraph(AgentState, context_schema=AgentContext)
    graph.add_node("resolve_context", context_agent)
    graph.add_node("retrieve_knowledge", retrieve_knowledge)
    graph.add_node("score_candidates", score_candidates)
    graph.add_node("compose_outfits", compose_outfits)
    graph.add_node("validate_constraints", validate_constraints)
    graph.add_node("repair_outfits", repair_outfits)
    graph.add_node("purchase_advice", purchase_advice)
    graph.add_node("explain_outfits", explain_outfits)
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
    return graph.compile()


outfit_agent = build_graph()


async def run_outfit_agent(
    profile: UserProfile,
    wardrobe: list[WardrobeItem],
    request: dict[str, Any],
    session,
) -> dict[str, Any]:
    trace_id = uuid.uuid4().hex
    profile_payload = {
        "id": profile.id,
        "explicit_style": profile.explicit_style,
        "learned_style_weights": profile.learned_style_weights or {},
    }
    initial_preferred_styles = (
        {request["style_override"]}
        if request.get("style_override")
        else preferred_styles(profile, request.get("goal") or "日常")
    )
    initial_state: AgentState = {
        "messages": [
            HumanMessage(
                content=json.dumps(
                    {
                        "request": request,
                        "profile": profile_payload,
                        "wardrobe_item_count": len(wardrobe),
                    },
                    ensure_ascii=False,
                )
            )
        ],
        "profile": profile_payload,
        "profile_object": profile,
        "request": request,
        "preferred_styles": initial_preferred_styles,
        "wardrobe": [],
        "wardrobe_objects": wardrobe,
        "session": session,
        "tool_rounds": 0,
        "repair_rounds": 0,
        "attempted_signatures": [],
        "route": "gather_context",
        "trace_id": trace_id,
        "trace": {"trace_id": trace_id},
    }
    result = await outfit_agent.ainvoke(
        initial_state,
        context=AgentContext(session=session, profile_id=profile.id),
        config={"recursion_limit": 20},
    )
    result["trace_id"] = trace_id
    return result
