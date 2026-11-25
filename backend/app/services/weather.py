from __future__ import annotations

import re
from datetime import date
from typing import Any

import httpx


async def resolve_weather_coordinates(location: str) -> tuple[float, float]:
    coordinate = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*",
        location or "",
    )
    if coordinate:
        return float(coordinate.group(1)), float(coordinate.group(2))

    city = (location or "广州").split(",", 1)[0].strip() or "广州"
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            response = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "zh", "format": "json"},
            )
            response.raise_for_status()
            results = response.json().get("results") or []
            if results:
                return float(results[0]["latitude"]), float(results[0]["longitude"])
    except Exception:
        pass
    return 23.1291, 113.2644


def _condition_from_code(code: int) -> str:
    if code == 0:
        return "晴"
    if code in (1, 2):
        return "多云"
    if code == 3:
        return "阴"
    if 45 <= code <= 48:
        return "雾"
    if 51 <= code <= 67 or 80 <= code <= 82 or 95 <= code <= 99:
        return "雨"
    if 71 <= code <= 77 or 85 <= code <= 86:
        return "雪"
    return "其他"


def _tips_for_weather(
    condition: str,
    feel_min: float,
    feel_max: float,
    rain_probability: float,
) -> list[str]:
    tips: list[str] = []
    gap = feel_max - feel_min
    if condition in {"雨", "雪"} or rain_probability >= 40:
        tips.append("有降水可能，优先穿防滑、防泼水且非网面鞋，避免鞋袜被打湿。")
    if gap >= 8:
        tips.append(f"早晚体感温差约 {round(gap, 1)}°C，建议采用可穿脱的叠穿。")
    if feel_min <= 14:
        tips.append("早晚偏凉，建议准备中层和外套。")
    elif feel_min < 21:
        tips.append("早晚或空调房可能偏凉，建议带一件轻薄春秋外套。")
    if feel_max >= 28:
        tips.append("午后偏热，内搭选择透气吸汗材质。")
    if not tips:
        tips.append("全天温度较平稳，以舒适和活动方便为主。")
    return tips


def _fallback_weather(location: str, target_date: date) -> dict[str, Any]:
    return {
        "date": target_date.isoformat(),
        "temperature": 22.0,
        "feels_like": 22.0,
        "outdoor_min": 18.0,
        "outdoor_max": 26.0,
        "feels_like_min": 18.0,
        "feels_like_max": 26.0,
        "indoor_temperature": 24.0,
        "indoor_temperature_note": "室内温度为估算值，实际受空调和通风影响。",
        "morning_temp": 19.0,
        "evening_temp": 22.0,
        "temperature_gap": 8.0,
        "precipitation_probability": 20.0,
        "condition": "晴",
        "humidity": 60.0,
        "location": location,
        "is_simulated": True,
        "is_rainy": False,
        "tips": ["早晚有一定温差，可准备轻薄外套。"],
    }


async def get_weather(location: str, target_date: str | None = None) -> dict[str, Any]:
    target = date.fromisoformat(target_date) if target_date else date.today()
    try:
        latitude, longitude = await resolve_weather_coordinates(location)
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "timezone": "auto",
                    "forecast_days": 7,
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code",
                    "daily": (
                        "temperature_2m_min,temperature_2m_max,"
                        "apparent_temperature_min,apparent_temperature_max,"
                        "precipitation_probability_max,weather_code"
                    ),
                    "hourly": "temperature_2m,apparent_temperature,precipitation_probability,weather_code",
                },
            )
            response.raise_for_status()
            payload = response.json()

        daily = payload.get("daily") or {}
        dates = daily.get("time") or []
        if target.isoformat() not in dates:
            target = date.fromisoformat(dates[0])
        index = dates.index(target.isoformat())
        temp_min = float(daily["temperature_2m_min"][index])
        temp_max = float(daily["temperature_2m_max"][index])
        feel_min = float(daily["apparent_temperature_min"][index])
        feel_max = float(daily["apparent_temperature_max"][index])
        rain_probability = float((daily.get("precipitation_probability_max") or [0])[index] or 0)
        condition = _condition_from_code(int(daily["weather_code"][index]))
        feels_like = round((feel_min + feel_max) / 2, 1)
        indoor = round(min(27.0, max(18.0, (temp_min + temp_max) / 2 + 2)), 1)

        hourly = payload.get("hourly") or {}
        hourly_times = hourly.get("time") or []
        target_prefix = target.isoformat()
        morning = next(
            (hourly["temperature_2m"][i] for i, value in enumerate(hourly_times)
             if value.startswith(f"{target_prefix}T08:00")),
            temp_min,
        )
        evening = next(
            (hourly["temperature_2m"][i] for i, value in enumerate(hourly_times)
             if value.startswith(f"{target_prefix}T20:00")),
            temp_max,
        )
        current = payload.get("current") or {}
        return {
            "date": target.isoformat(),
            "temperature": feels_like,
            "feels_like": feels_like,
            "outdoor_min": temp_min,
            "outdoor_max": temp_max,
            "feels_like_min": feel_min,
            "feels_like_max": feel_max,
            "indoor_temperature": indoor,
            "indoor_temperature_note": "室内温度为估算值，实际受空调和通风影响。",
            "morning_temp": float(morning),
            "evening_temp": float(evening),
            "temperature_gap": round(feel_max - feel_min, 1),
            "precipitation_probability": rain_probability,
            "condition": condition,
            "humidity": float(current.get("relative_humidity_2m", 60.0)),
            "location": location,
            "is_simulated": False,
            "is_rainy": condition in {"雨", "雪"} or rain_probability >= 40,
            "tips": _tips_for_weather(condition, feel_min, feel_max, rain_probability),
        }
    except Exception:
        return _fallback_weather(location, target)


def build_temperature_profile(
    feels_like: float,
    *,
    feel_min: float | None = None,
    feel_max: float | None = None,
) -> dict[str, Any]:
    minimum = feel_min if feel_min is not None else feels_like
    maximum = feel_max if feel_max is not None else feels_like
    gap = maximum - minimum

    if feels_like <= 5:
        label = "寒冷"
    elif feels_like <= 14:
        label = "偏凉"
    elif feels_like <= 22:
        label = "微凉"
    elif feels_like <= 27:
        label = "舒适偏暖"
    elif feels_like <= 32:
        label = "偏热"
    else:
        label = "炎热"

    allowed_seasons: set[str] = set()
    if maximum >= 24:
        allowed_seasons.add("夏")
    if minimum < 24 and maximum >= 10:
        allowed_seasons.update({"春", "秋"})
    if minimum <= 14:
        allowed_seasons.add("冬")
    if not allowed_seasons:
        allowed_seasons.add("夏" if feels_like > 27 else "春")

    layers = {"base"}
    if minimum <= 15 or feels_like <= 12:
        layers.add("mid")
    if minimum < 21 or gap >= 7 or feels_like <= 18:
        layers.add("outer")
    if feels_like <= 8:
        layers.update({"mid", "outer"})
    if maximum >= 30 and minimum >= 22:
        layers.discard("mid")
        layers.discard("outer")

    profile: dict[str, Any] = {
        "label": label,
        "allowed_seasons": [
            season for season in ("春", "夏", "秋", "冬") if season in allowed_seasons
        ],
        "layers": [
            layer for layer in ("base", "mid", "outer") if layer in layers
        ],
        "temperature_range": [round(minimum, 1), round(maximum, 1)],
    }
    if "outer" in layers and minimum < 21:
        profile["advice"] = "早晚或空调房偏凉，建议带一件可穿脱的春秋薄外套。"
    elif gap >= 7:
        profile["advice"] = "早晚温差较大，建议准备轻薄外套。"
    elif feels_like <= 14:
        profile["advice"] = "体感偏凉，建议使用中层和外套。"
    return profile
