from __future__ import annotations

import json

from app.agent.nodes.composition import has_usable_candidate
from app.agent.state import AgentState


async def validate_constraints(state: AgentState) -> AgentState:
    candidates = state["candidate_details"]
    usable_slots = {
        slot
        for slot in ("base", "mid", "outer", "bottom", "shoes")
        if has_usable_candidate(candidates.get(slot, []))
    }
    mandatory = (
        {"base", "bottom", "shoes"}
        | set(state["temperature_profile"].get("layers", []))
        | set(state["request"].get("required_slots", []))
    )
    required_slots = mandatory & usable_slots
    excluded_ids = set(state["request"].get("exclude_item_ids", []))
    weather = state["weather"]
    rainy = bool(weather.get("is_rainy")) or weather.get("condition") in {"雨", "雪"}
    shoe_is_safe = {
        candidate["item_id"]: bool(candidate.get("rain_safe", True))
        for candidate in candidates.get("shoes", [])
    }

    validated: list[dict] = []
    violations: list[str] = []
    attempted_signatures = set(state.get("attempted_signatures", []))
    for outfit in state.get("outfits", []):
        item_ids = [part["item_id"] for part in outfit.get("parts", [])]
        layers = {part["layer"] for part in outfit.get("parts", [])}
        signature = tuple(
            sorted((part["layer"], part["item_id"]) for part in outfit.get("parts", []))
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
                part["item_id"]
                for part in outfit["parts"]
                if part["layer"] == "shoes"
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
    if state.get("constraint_violations") and int(state.get("repair_rounds", 0)) < 2:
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
