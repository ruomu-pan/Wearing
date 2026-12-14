from __future__ import annotations

import json
from typing import Any

from app.agent.nodes.common import get_value, preferred_style_set
from app.agent.state import AgentState
from app.services.body_profile import build_purchase_suggestions
from app.services.layering import LAYER_ORDER, layer_slots
from app.services.scoring import color_harmony_score


def pick_candidate(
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


def has_usable_candidate(candidates: list[dict[str, Any]]) -> bool:
    return any(
        not candidate.get("excluded") and candidate.get("score", 0) > 0
        for candidate in candidates
    )


async def compose_outfits(state: AgentState) -> AgentState:
    request = state["request"]
    profile = state.get("profile") or {}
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
        if slot != "accessory" and not has_usable_candidate(candidates.get(slot, [])):
            missing_categories.append(slot)

    for index in range(max_outfits):
        parts: list[dict[str, Any]] = []
        outfit_score = 0.0
        selected_items: list[dict[str, Any]] = []
        for slot in slots:
            selected = pick_candidate(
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
            if signature in seen_signatures or signature_key in attempted_signatures:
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

    wardrobe_items = state.get("wardrobe_snapshot") or state.get("wardrobe_objects", [])
    suggestions = build_purchase_suggestions(
        missing_categories=sorted(set(missing_categories)),
        profile=profile,
        preferred_styles=preferred_style_set(state),
        weather=state["weather"],
        temperature_profile=temperature_profile,
        wardrobe_styles={
            str(tag)
            for item in wardrobe_items
            for tag in (get_value(item, "style_tags", []) or [])
        },
        wardrobe_colors={
            str(value)
            for item in wardrobe_items
            if (value := get_value(item, "color"))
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
