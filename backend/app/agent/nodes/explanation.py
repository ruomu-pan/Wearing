from __future__ import annotations

import json
from typing import Any

from app.agent.nodes.common import preferred_style_set
from app.agent.state import AgentState
from app.services.llm import LLMService


def fallback_explanations(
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

    profile = state.get("profile") or {}
    candidate_dump = {
        category: values[: state["request"].get("top_k", 5)]
        for category, values in state.get("candidate_details", {}).items()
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
            "preferred_styles": sorted(preferred_style_set(state)),
            "temperature_profile": state["temperature_profile"],
            "weather": state["weather"],
            "rag_knowledge": rag_text,
            "outfits": outfits,
            "candidates": candidate_dump,
            "explicit_style": profile.get("explicit_style"),
            "memory_summary": state.get("memory_summary", {}),
            "dialogue_context": state.get("dialogue_context", [])[-4:],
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
            for item in fallback_explanations(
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
                (
                    item
                    for item in explanations
                    if item.get("outfit_id") == outfit["outfit_id"]
                ),
                None,
            )
            explanation = match.get("explanation") if isinstance(match, dict) else None
            if isinstance(explanation, str) and explanation.strip():
                citations = []
                raw_citations = (
                    match.get("citations", [])
                    if isinstance(match, dict)
                    else []
                )
                for citation in raw_citations:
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
            "outfits": fallback_explanations(
                outfits,
                state["temperature_profile"],
                state["weather"].get("tips", []),
            ),
            "llm_used": False,
        }
