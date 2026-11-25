from __future__ import annotations

from typing import Any

from app.db.models import UserProfile
from app.services.scoring import is_rainy_weather


def _value(profile: UserProfile | dict, key: str, default=None):
    if isinstance(profile, dict):
        return profile.get(key, default)
    return getattr(profile, key, default)


def build_body_advice(profile: UserProfile | dict, category: str) -> str | None:
    height_cm = _value(profile, "height_cm")
    weight_kg = _value(profile, "weight_kg")
    bust_cm = _value(profile, "bust_cm")
    waist_cm = _value(profile, "waist_cm")
    hip_cm = _value(profile, "hip_cm")
    shoe_size = _value(profile, "shoe_size")
    shoe_size_system = _value(profile, "shoe_size_system", "EU") or "EU"
    if category == "shoes" and shoe_size:
        size_text = f"优先按 {shoe_size:g} 码（{shoe_size_system}）筛选"
        if height_cm:
            return f"{size_text}；鞋型与裤长配合，避免鞋底和裤脚堆叠过多。"
        return f"{size_text}，同时确认鞋楦宽度和雨天防滑性能。"
    if not _value(profile, "measurements_consent", False):
        return None
    if category == "bottom":
        if waist_cm and hip_cm and hip_cm - waist_cm >= 18:
            return "优先选择腰臀过渡自然、面料有垂感的款式，避免臀部过紧。"
        if height_cm and height_cm < 160:
            return "建议选择高腰或九分款式，视觉上拉长腿部比例。"
        return "按身高和日常场景优先选择合身、活动方便的下装。"
    if category in {"top", "outer", "mid"}:
        if bust_cm and waist_cm and bust_cm - waist_cm >= 12:
            return "优先选择肩线合适、胸腰差有余量的剪裁，避免胸前或袖窿过紧。"
        if weight_kg is not None:
            return "优先选择剪裁清晰的单品，避免过于宽松或紧绷。"
    return None


def build_purchase_suggestions(
    missing_categories: list[str],
    profile: UserProfile | dict,
    preferred_styles: set[str],
    weather: dict[str, Any] | None = None,
    temperature_profile: dict[str, Any] | None = None,
    wardrobe_styles: set[str] | None = None,
    wardrobe_colors: set[str] | None = None,
) -> list[dict[str, Any]]:
    weather = weather or {}
    temperature_profile = temperature_profile or {}
    wardrobe_styles = wardrobe_styles or set()
    wardrobe_colors = wardrobe_colors or set()
    category_labels = {
        "outer": "外套",
        "mid": "中层",
        "base": "内搭",
        "bottom": "下装",
        "shoes": "鞋履",
        "accessory": "配饰",
        "socks": "袜子",
    }
    base_keywords = {
        "outer": ["外套", "风衣", "大衣"],
        "mid": ["针织衫", "卫衣", "开衫"],
        "base": ["衬衫", "T恤", "打底衫"],
        "bottom": ["长裤", "半身裙", "牛仔裤"],
        "shoes": ["运动鞋", "乐福鞋", "短靴"],
        "socks": ["棉质中筒袜", "透气船袜"],
        "accessory": ["腕表", "简约耳饰", "帆布包"],
    }
    suggestions: list[dict[str, Any]] = []
    categories = list(dict.fromkeys([*missing_categories, "socks", "accessory"]))
    rainy = is_rainy_weather(weather)
    feel_min = float(weather.get("feels_like_min") or weather.get("morning_temp") or 20)
    feel_max = float(weather.get("feels_like_max") or weather.get("evening_temp") or 24)
    style_set = set(preferred_styles) | set(wardrobe_styles)
    style_text = "、".join(sorted(style_set)[:3]) or "简约休闲"
    if {"商务", "正式", "通勤"} & style_set:
        palette = "海军蓝、炭灰、米白"
    elif {"运动", "街头", "户外"} & style_set:
        palette = "黑灰、银白、深蓝"
    else:
        palette = "燕麦色、雾灰、深卡其"
    closet_color_text = "、".join(sorted(wardrobe_colors)[:3])

    detail_templates = {
        "base": {
            "title": "纯色透气基础款内搭",
            "style": "简约休闲",
            "fit": "选择肩线贴合、胸围保留 4-8cm 活动量的版型。",
        },
        "mid": {
            "title": "细针织中层或轻薄卫衣",
            "style": "休闲叠穿",
            "fit": "选择能放进外套内、袖口不过度堆积的轻薄中层。",
        },
        "outer": {
            "title": "短款轻薄春秋夹克",
            "style": "简约休闲",
            "fit": "肩线略宽、衣长到髋骨附近，便于早晚穿脱。",
        },
        "bottom": {
            "title": "垂感直筒长裤",
            "style": "日常通勤",
            "fit": "选择胯部有余量、裤脚不过度堆叠的直筒或微锥版型。",
        },
        "shoes": {
            "title": "低帮休闲鞋",
            "style": "休闲",
            "fit": "重点确认鞋楦宽度、防滑大底和日常步行的缓震性。",
        },
        "socks": {
            "title": "棉质中筒袜",
            "style": "基础百搭",
            "fit": "袜筒高于鞋口 3-5cm，颜色与裤子或鞋子呼应。",
        },
        "accessory": {
            "title": "简约金属腕表与质感小包",
            "style": "轻量点缀",
            "fit": "全身只保留 1-2 个视觉焦点，避免配饰抢过主穿搭。",
        },
    }

    for category in categories:
        advice = build_body_advice(profile, category)
        label = category_labels.get(category, category)
        keywords = list(base_keywords.get(category, ["基础款"]))
        detail = dict(detail_templates[category])
        style = detail["style"]
        color = palette
        fit_advice = detail["fit"]
        if category == "shoes" and rainy:
            reason = "雨雪天气只推荐防水、防滑鞋履；当前衣橱没有符合条件的鞋。"
            keywords = ["防水防滑鞋", "皮质短靴", "雨靴"]
            detail["title"] = "防泼水防滑短靴"
            style = "机能休闲"
            color = "深棕、黑色或炭灰"
            fit_advice = "优先选包覆性好、纹路深且鞋底抓地力强的短靴。"
        elif category == "outer" and feel_min < 21:
            reason = "早晚或空调房可能偏凉，建议补充一件可穿脱的轻薄春秋外套。"
            keywords = ["轻薄夹克", "薄风衣", "针织开衫"]
            style = "简约层次感"
            fit_advice = "短款或及髋长度更利于比例，内里要能容纳一件薄中层。"
        elif category == "mid":
            reason = "早晚温差需要可穿脱的中间层，同时避免外套内显得臃肿。"
            keywords = ["细针织衫", "轻薄卫衣", "薄开衫"]
        elif category == "base" and feel_max >= 25:
            reason = "午后偏暖，内搭应优先选择透气、吸汗且不贴身的材质。"
            keywords = ["纯棉T恤", "亚麻混纺", "轻薄衬衫"]
        elif category == "bottom":
            reason = "下装应与现有上装和鞋型形成稳定比例，并兼顾全天活动。"
            keywords = ["直筒长裤", "微锥休闲裤", "垂感半身裙"]
        elif category == "socks":
            reason = "袜子属于贴身层，不要求先上传衣柜；建议按鞋型和温度搭配。"
            if rainy:
                keywords = ["速干中筒袜", "备用棉袜"]
                fit_advice = "雨天准备一双备用袜，选择快干材质并避免过厚堆叠。"
            elif feel_max >= 27:
                keywords = ["薄棉船袜", "透气中筒袜"]
                color = "白色、肤色或与鞋同色"
            else:
                keywords = ["棉质中筒袜", "羊毛混纺袜"]
                color = "米白、燕麦色或深灰"
        elif category == "accessory":
            reason = "即使衣柜没有上传饰品，也可以用少量配饰提升完整度。"
            if "正式" in preferred_styles or "商务" in preferred_styles:
                keywords = ["腕表", "简洁金属饰品", "通勤包"]
                color = "银色、黑色或深棕"
            else:
                keywords = ["腕表", "简约耳饰", "帆布包"]
        else:
            reason = f"当前衣橱没有可用的{label}候选，建议优先补充。"
        reason = (
            f"{reason} 结合你的历史风格偏好（{style_text}）"
            + (f"和衣柜常见颜色（{closet_color_text}）" if closet_color_text else "")
            + f"，建议选择“{detail['title']}”，主色优先考虑 {color}，"
            f"并采用{style}方向。"
        )
        suggestions.append(
            {
                "category": category,
                "title": detail["title"],
                "reason": reason,
                "keywords": keywords,
                "style": style,
                "color": color,
                "fit_advice": fit_advice,
                "body_advice": advice,
                "image_url": None,
                "preferred_styles": sorted(preferred_styles),
            }
        )
    return suggestions
