from __future__ import annotations

from typing import Any

from app.db.models import WardrobeItem


LAYER_ORDER = ["outer", "mid", "base", "bottom", "shoes", "accessory"]


def layer_slots(temperature_profile: dict[str, Any]) -> list[str]:
    labels = temperature_profile.get("layers", ["base"])
    slots: list[str] = []
    if "outer" in labels:
        slots.append("outer")
    if "mid" in labels:
        slots.append("mid")
    if "base" in labels:
        slots.append("base")
    slots.extend(["bottom", "shoes"])
    return slots


def assign_item_layers(items: list[WardrobeItem], slots: list[str]) -> dict[str, list[WardrobeItem]]:
    buckets: dict[str, list[WardrobeItem]] = {slot: [] for slot in slots}
    for item in items:
        if item.layer_role in buckets:
            buckets[item.layer_role].append(item)
        elif item.category in buckets:
            buckets[item.category].append(item)
    return buckets
