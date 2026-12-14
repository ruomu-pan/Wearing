from __future__ import annotations

from types import SimpleNamespace
from typing import Any


def get_value(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def as_item_view(item: Any) -> Any:
    """Converts wardrobe snapshots into attribute objects for scoring services."""

    if isinstance(item, dict):
        return SimpleNamespace(**item)
    return item


def preferred_style_set(state: dict[str, Any]) -> set[str]:
    values = state.get("preferred_styles") or []
    if isinstance(values, str):
        return {values}
    return {str(value) for value in values}
