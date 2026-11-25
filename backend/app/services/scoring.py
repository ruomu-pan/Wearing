from __future__ import annotations

from typing import Any

from app.db.models import WardrobeItem
from app.domain.schemas import CandidateDetail


STYLE_GROUPS = {
    "简约": {"基础", "纯色", "通勤", "商务"},
    "休闲": {"日常", "街头", "宽松", "运动"},
    "正式": {"商务", "正装", "面试", "会议"},
    "户外": {"旅行", "运动", "机能", "防风"},
}

CATEGORY_NAMES = {
    "top": "上装",
    "bottom": "下装",
    "shoes": "鞋履",
    "accessory": "配饰",
}

NEUTRAL_COLOR_TOKENS = {
    "黑",
    "白",
    "灰",
    "米",
    "卡其",
    "驼",
    "棕",
    "银",
    "牛仔",
}
WARM_COLOR_TOKENS = {"红", "橙", "黄", "棕", "驼", "酒红"}
COOL_COLOR_TOKENS = {"蓝", "绿", "紫", "青", "灰", "黑"}


def display_item_name(item: WardrobeItem) -> str:
    name = (item.name or "").strip()
    if name and "?" not in name and "\ufffd" not in name:
        return name
    description = (item.metadata_json or {}).get("description", "").strip()
    if description:
        return description[:36]
    return f"{CATEGORY_NAMES.get(item.category, '衣物')} #{item.id}"


def preferred_styles(profile: Any, goal: str) -> set[str]:
    if isinstance(profile, dict):
        explicit_style = profile.get("explicit_style")
        weights = profile.get("learned_style_weights") or {}
    else:
        explicit_style = profile.explicit_style
        weights = profile.learned_style_weights or {}
    if explicit_style:
        return {explicit_style}
    if weights:
        return {style for style, weight in weights.items() if weight >= 0.5}
    if goal in {"通勤", "work", "office"}:
        return STYLE_GROUPS["简约"]
    if goal in {"运动", "sport", "gym"}:
        return STYLE_GROUPS["户外"]
    if goal in {"约会", "date"}:
        return STYLE_GROUPS["正式"]
    return STYLE_GROUPS["休闲"]


def style_match_score(item: WardrobeItem, preferred: set[str]) -> float:
    tags = {tag.lower() for tag in item.style_tags}
    hit = 0.0
    for style in preferred:
        if style in tags:
            hit += 1.0
    return min(hit * 3.0, 6.0)


def goal_match_score(item: WardrobeItem, goal: str) -> float:
    aliases = {
        "通勤": {"通勤", "上班", "商务", "简约"},
        "运动": {"运动", "户外", "健身"},
        "约会": {"约会", "正式", "优雅"},
        "日常": {"日常", "休闲", "周末"},
    }
    tokens = set(item.usage_tags)
    return 5.0 if tokens & aliases.get(goal, set()) else 0.0


def color_family(color: str) -> str:
    text = (color or "").lower()
    if any(token in text for token in NEUTRAL_COLOR_TOKENS):
        return "neutral"
    if any(token in text for token in WARM_COLOR_TOKENS):
        return "warm"
    if any(token in text for token in COOL_COLOR_TOKENS):
        return "cool"
    return "unknown"


def color_harmony_score(colors: list[str]) -> float:
    families = {color_family(color) for color in colors if color}
    if not families or families <= {"neutral"}:
        return 2.0
    if "unknown" in families or len(families) <= 2:
        return 1.0
    return 0.0


def is_temperature_compatible(item: WardrobeItem, allowed_seasons: list[str]) -> bool:
    if not item.season_tags:
        return False
    canonical: set[str] = set()
    for tag in item.season_tags:
        text = str(tag)
        if "四季" in text:
            canonical.update({"春", "夏", "秋", "冬"})
        else:
            canonical.update(
                season for season in ("春", "夏", "秋", "冬") if season in text
            )
    return bool(canonical & set(allowed_seasons))


def is_rainy_weather(weather: dict[str, Any]) -> bool:
    probability = float(weather.get("precipitation_probability") or 0)
    return (
        bool(weather.get("is_rainy"))
        or weather.get("condition") in {"雨", "雪"}
        or probability >= 30
    )


def shoe_weather_ineligible(item: WardrobeItem, weather: dict[str, Any]) -> bool:
    return item.category == "shoes" and is_rainy_weather(weather) and not item.rain_safe


def score_item(
    item: WardrobeItem,
    *,
    allowed_seasons: list[str],
    goal: str,
    preferred: set[str],
    weather: dict[str, Any],
    favorite_bonus: float = 0.0,
) -> CandidateDetail:
    breakdown: dict[str, float] = {}
    reasons: list[str] = []

    temperature_match = 3.0 if is_temperature_compatible(item, allowed_seasons) else 0.0
    breakdown["temperature"] = temperature_match
    if temperature_match:
        reasons.append("季节与当前温度匹配")
    else:
        reasons.append("季节标签不完全匹配，作为低优先候选")

    goal_score = goal_match_score(item, goal)
    breakdown["goal"] = goal_score
    if goal_score:
        reasons.append("使用场景匹配")

    style_score = style_match_score(item, preferred)
    breakdown["style"] = style_score
    if style_score:
        reasons.append("符合当前风格偏好")

    if favorite_bonus:
        breakdown["favorite"] = favorite_bonus
        reasons.append("用户对这件衣物有较高喜爱度")

    if item.category == "shoes" and is_rainy_weather(weather):
        rain_score = 3.0 if item.rain_safe else -3.0
        breakdown["weather"] = rain_score
        if rain_score > 0:
            reasons.append("标有可雨天穿着，优先应对雨雪天气")
        else:
            reasons.append("未标记雨天适用，雨雪天仅作备用")

    total = 5.0 + sum(breakdown.values())
    return CandidateDetail(
        item_id=item.id,
        name=display_item_name(item),
        score=round(total, 2),
        breakdown=breakdown,
        reasons=reasons,
    )
