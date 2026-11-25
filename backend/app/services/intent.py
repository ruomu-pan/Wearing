from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any

from app.services.llm import LLMService


GOALS = {
    "通勤": ("通勤", "上班", "工作", "开会", "面试"),
    "约会": ("约会", "见面", "聚会"),
    "运动": ("运动", "健身", "跑步", "户外"),
    "日常": ("日常", "休闲", "上课", "逛街"),
    "旅行": ("旅行", "出游", "旅游"),
}
STYLES = ("简约", "休闲", "正式", "复古", "街头", "运动", "优雅", "甜美", "商务")
AGENT_SLOTS = ("base", "mid", "outer", "bottom", "shoes", "accessory")
SLOT_ALIASES = {
    "base": "base",
    "内搭": "base",
    "打底": "base",
    "mid": "mid",
    "中层": "mid",
    "outer": "outer",
    "外套": "outer",
    "bottom": "bottom",
    "下装": "bottom",
    "shoes": "shoes",
    "鞋履": "shoes",
    "accessory": "accessory",
    "配饰": "accessory",
}


def fallback_parse(message: str) -> dict[str, Any]:
    goal_text = message.replace("运动鞋", "")
    goal = next(
        (
            canonical
            for canonical, aliases in GOALS.items()
            if any(alias in goal_text for alias in aliases)
        ),
        "日常",
    )
    style = _style_from_message(message)
    target = _parse_target_date(message)
    exclusion_ids: list[int] = []
    required_slots = _required_slots_from_message(message)
    return {
        "goal": goal,
        "style_override": style,
        "layering": (
            any(token in message for token in ("叠穿", "保暖", "冷", "秋冬"))
            or "outer" in required_slots
        ),
        "keywords": _keyword_list(goal, style, required_slots),
        "target_date": target,
        "exclude_item_ids": exclusion_ids,
        "required_slots": required_slots,
    }


def _style_from_message(message: str) -> str | None:
    """Avoid treating a rejected category such as 运动鞋 as a style intent."""
    style_text = message.replace("运动鞋", "")
    return next((item for item in STYLES if item in style_text), None)


def _required_slots_from_message(message: str) -> list[str]:
    slots: set[str] = set()
    slot_terms = {
        "outer": ("外套", "夹克", "风衣", "开衫"),
        "mid": ("中层", "叠穿", "卫衣", "针织"),
        "base": ("内搭", "打底"),
        "bottom": ("下装", "裤子", "长裤", "裙子"),
        "shoes": ("鞋子", "鞋履"),
        "accessory": ("配饰", "饰品", "袜子"),
    }
    negative_prefixes = ("不穿", "不想穿", "不要", "别穿", "去掉", "换掉")
    for slot, terms in slot_terms.items():
        for term in terms:
            if term not in message:
                continue
            if any(f"{negative}{term}" in message for negative in negative_prefixes):
                continue
            slots.add(slot)
            break
    return [slot for slot in AGENT_SLOTS if slot in slots]


def _keyword_list(goal: str, style: str | None, required_slots: list[str]) -> list[str]:
    labels = {
        "outer": "外套",
        "mid": "中层",
        "base": "内搭",
        "bottom": "下装",
        "shoes": "鞋履",
        "accessory": "配饰",
    }
    keywords = [goal] if goal else []
    if style:
        keywords.append(style)
    keywords.extend(labels[slot] for slot in required_slots)
    return list(dict.fromkeys(keywords))


def _normalize_slots(value: Any) -> list[str]:
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, list):
        values = value
    else:
        values = []
    slots = {
        SLOT_ALIASES[str(item).strip()]
        for item in values
        if str(item).strip() in SLOT_ALIASES
    }
    return [slot for slot in AGENT_SLOTS if slot in slots]


def _normalize_goal(value: Any, message: str) -> str:
    text = f"{value or ''} {message}"
    if any(alias in text for alias in GOALS["通勤"]):
        return "通勤"
    if any(alias in text for alias in GOALS["约会"]):
        return "约会"
    if any(
        alias in text.replace("运动鞋", "")
        for alias in GOALS["运动"]
    ):
        return "运动"
    if any(alias in text for alias in GOALS["旅行"]):
        return "旅行"
    return "日常"


def _parse_target_date(message: str) -> str:
    today = date.today()
    if "后天" in message:
        return (today + timedelta(days=2)).isoformat()
    if "明天" in message:
        return (today + timedelta(days=1)).isoformat()
    explicit = re.search(r"20\d{2}[-/年]\d{1,2}[-/月]\d{1,2}", message)
    if explicit:
        normalized = explicit.group().replace("年", "-").replace("月", "-").replace("日", "")
        try:
            return date.fromisoformat(normalized).isoformat()
        except ValueError:
            pass
    return today.isoformat()


def _coerce_target_date(value: Any, fallback_message: str) -> str:
    if any(token in fallback_message for token in ("后天", "明天", "今天")):
        return _parse_target_date(fallback_message)
    explicit_message_date = re.search(
        r"20\d{2}[-/年]\d{1,2}[-/月]\d{1,2}",
        fallback_message,
    )
    if explicit_message_date:
        normalized = (
            explicit_message_date.group()
            .replace("年", "-")
            .replace("月", "-")
            .replace("日", "")
            .replace("/", "-")
        )
        try:
            return date.fromisoformat(normalized).isoformat()
        except ValueError:
            pass
    raw = str(value or "").strip()
    if raw:
        if "后天" in raw:
            return (date.today() + timedelta(days=2)).isoformat()
        if "明天" in raw or raw.lower() == "tomorrow":
            return (date.today() + timedelta(days=1)).isoformat()
        if "今天" in raw or raw.lower() == "today":
            return date.today().isoformat()
        match = re.search(r"20\d{2}[-/年]\d{1,2}[-/月]\d{1,2}", raw)
        if match:
            normalized = (
                match.group()
                .replace("年", "-")
                .replace("月", "-")
                .replace("日", "")
                .replace("/", "-")
            )
            try:
                return date.fromisoformat(normalized).isoformat()
            except ValueError:
                pass
    return _parse_target_date(fallback_message)


def _fallback_exclusions(message: str, wardrobe: list[dict[str, Any]]) -> list[int]:
    if not any(
        token in message
        for token in ("不想", "不要", "别穿", "避开", "换掉", "换一个", "重新配")
    ):
        return []
    excluded: list[int] = []
    category_terms = {
        "外套": "outer",
        "上装": "top",
        "下装": "bottom",
        "鞋": "shoes",
        "运动鞋": "sneaker",
        "网面鞋": "shoes",
        "配饰": "accessory",
    }
    active_terms = {term: legacy for term, legacy in category_terms.items() if term in message}
    if "运动鞋" in active_terms:
        active_terms.pop("鞋", None)
    for item in wardrobe:
        text = f"{item.get('name', '')} {item.get('description', '')}".lower()
        if any(term in text or legacy == item.get("category") or legacy == item.get("layer_role")
               for term, legacy in active_terms.items()):
            excluded.append(int(item["id"]))
    return sorted(set(excluded))


def _normalize_item_ids(value: Any) -> list[int]:
    if not isinstance(value, list):
        return []
    ids: set[int] = set()
    for item in value:
        try:
            ids.add(int(item))
        except (TypeError, ValueError):
            continue
    return sorted(ids)


def build_rule_request(
    message: str,
    wardrobe: list[dict[str, Any]] | None = None,
    previous_request: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fallback = fallback_parse(message)
    previous = previous_request or {}
    fallback["exclude_item_ids"] = _fallback_exclusions(message, wardrobe or [])
    if previous.get("goal"):
        fallback["goal"] = previous["goal"]
    if previous.get("style_override"):
        fallback["style_override"] = previous["style_override"]
    if previous.get("target_date"):
        fallback["target_date"] = previous["target_date"]
    if "明天" in message or "后天" in message or re.search(r"20\d{2}[-/]", message):
        fallback["target_date"] = _parse_target_date(message)
    fallback["exclude_item_ids"] = sorted(
        set(_normalize_item_ids(previous.get("exclude_item_ids", [])))
        | set(fallback["exclude_item_ids"])
    )
    fallback["required_slots"] = [
        slot
        for slot in AGENT_SLOTS
        if slot
        in set(_normalize_slots(previous.get("required_slots", [])))
        | set(fallback["required_slots"])
    ]
    return fallback


async def parse_user_request(
    message: str,
    wardrobe: list[dict[str, Any]] | None = None,
    history: list[dict[str, str]] | None = None,
    previous_request: dict[str, Any] | None = None,
) -> dict[str, Any]:
    wardrobe = wardrobe or []
    previous = previous_request or {}
    fallback = build_rule_request(message, wardrobe, previous)
    system = (
        "你是穿搭需求解析器。把用户自然语言提取为 JSON。"
        "只输出 goal、style_override、layering、keywords、target_date、"
        "exclude_item_ids、required_slots 七个字段；"
        "style_override 无法确定时返回 null。"
        "exclude_item_ids 只能从给定衣柜候选中选 ID。"
        "required_slots 只能从 base、mid、outer、bottom、shoes、accessory 中选，"
        "用户明确要求加入或保留某层时必须写入该字段。"
    )
    user_payload = json.dumps(
        {
            "message": message,
            "history": (history or [])[-8:],
            "previous_request": previous,
            "deterministic_required_slots": fallback["required_slots"],
            "wardrobe": wardrobe,
        },
        ensure_ascii=False,
    )
    try:
        parsed = await LLMService().complete_json(system, user_payload)
        parsed_style = parsed.get("style_override")
        if parsed_style == "运动" and _style_from_message(message) is None:
            parsed_style = previous.get("style_override")
        parsed_keywords = parsed.get("keywords") or fallback["keywords"]
        if not isinstance(parsed_keywords, list):
            parsed_keywords = fallback["keywords"]
        if "运动鞋" in message and _style_from_message(message) is None:
            parsed_keywords = [keyword for keyword in parsed_keywords if keyword != "运动"]
        required_slots = [
            slot
            for slot in AGENT_SLOTS
            if slot
            in (
                set(_normalize_slots(previous.get("required_slots", [])))
                | set(_normalize_slots(parsed.get("required_slots")))
                | set(fallback["required_slots"])
            )
        ]
        parsed_keywords = list(
            dict.fromkeys(
                [
                    *parsed_keywords,
                    *_keyword_list("", None, required_slots)[0:],
                ]
            )
        )
        return {
            "goal": _normalize_goal(
                parsed.get("goal") or previous.get("goal") or fallback["goal"],
                message,
            ),
            "style_override": parsed_style or fallback["style_override"],
            "layering": (
                bool(parsed.get("layering", fallback["layering"]))
                or bool({"outer", "mid"} & set(required_slots))
            ),
            "keywords": parsed_keywords,
            "target_date": _coerce_target_date(
                parsed.get("target_date"),
                message,
            ),
            "exclude_item_ids": sorted(
                set(_normalize_item_ids(previous.get("exclude_item_ids", [])))
                | set(
                    _normalize_item_ids(parsed.get("exclude_item_ids"))
                    or fallback["exclude_item_ids"]
                )
            ),
            "required_slots": required_slots,
        }
    except Exception:
        return fallback
