from __future__ import annotations

from typing import Any

from app.agent.nodes.common import as_item_view, get_value, preferred_style_set
from app.agent.state import AgentState
from app.services.scoring import is_temperature_compatible, score_item, shoe_weather_ineligible


async def score_candidates(state: AgentState) -> AgentState:
    request = state["request"]
    goal = request.get("goal") or "日常"
    profile = state.get("profile") or {}
    temperature_profile = state["temperature_profile"]
    allowed_seasons = temperature_profile["allowed_seasons"]
    use_favorites = not profile.get("explicit_style")
    excluded_item_ids = set(request.get("exclude_item_ids", []))
    weather_ineligible_ids: set[int] = set()
    preferred = preferred_style_set(state)

    by_category: dict[str, list[dict[str, Any]]] = {
        "base": [],
        "mid": [],
        "outer": [],
        "bottom": [],
        "shoes": [],
        "accessory": [],
    }
    raw_wardrobe = state.get("wardrobe_snapshot") or state.get("wardrobe_objects", [])
    for raw_item in raw_wardrobe:
        item = as_item_view(raw_item)
        category = get_value(item, "category")
        layer_role = get_value(item, "layer_role")
        if category == "top" and layer_role in {"base", "mid", "outer"}:
            slot = layer_role
        else:
            slot = category
        if slot not in by_category:
            continue
        compatible = is_temperature_compatible(item, allowed_seasons)
        detail = score_item(
            item,
            allowed_seasons=allowed_seasons,
            goal=goal,
            preferred=preferred,
            weather=state["weather"],
            favorite_bonus=(
                max(0, int(get_value(item, "favorite_score", 3) or 3) - 3) * 0.8
                if use_favorites
                else 0.0
            ),
        )
        candidate = {
            **detail.model_dump(),
            "compatible": compatible,
            "layer_role": layer_role,
            "color": get_value(item, "color"),
            "formality": get_value(item, "formality", 2),
            "image_path": get_value(item, "image_path"),
            "rain_safe": bool(get_value(item, "rain_safe", False)),
            "style_tags": list(get_value(item, "style_tags", []) or []),
        }
        if not compatible:
            candidate["score"] = 0.0
            candidate["excluded"] = True
            candidate["hard_ineligible"] = True
            candidate["reasons"] = ["季节与当前温度不匹配，硬约束过滤"]
        elif detail.item_id in excluded_item_ids:
            candidate["score"] = 0.0
            candidate["excluded"] = True
            candidate["reasons"] = ["用户明确排除这件衣物"]
        elif shoe_weather_ineligible(item, state["weather"]):
            candidate["score"] = 0.0
            candidate["excluded"] = True
            candidate["weather_ineligible"] = True
            candidate["reasons"] = ["雨天规则：未标记防水的鞋履不参与本次推荐"]
            weather_ineligible_ids.add(detail.item_id)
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
