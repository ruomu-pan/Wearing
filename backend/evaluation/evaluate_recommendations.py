from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.agent.graph import score_candidates, compose_outfits, validate_constraints
from app.services.intent import build_rule_request
from app.services.scoring import is_rainy_weather, is_temperature_compatible
from app.services.weather import build_temperature_profile


ROOT = Path(__file__).parent
REPORT_DIR = Path(
    os.environ.get("RECOMMENDATION_REPORT_DIR", str(ROOT / "reports"))
)
GOLDEN_CASES_PATH = Path(
    os.environ.get(
        "RECOMMENDATION_GOLDEN_CASES_PATH",
        str(ROOT / "golden_cases.json"),
    )
)
WEATHERS = {
    "spring": dict(date="2026-03-20", condition="多云", feels_like=21, feels_like_min=18,
                   feels_like_max=24, morning_temp=18, evening_temp=22,
                   precipitation_probability=10, is_rainy=False),
    "summer": dict(date="2026-07-20", condition="晴", feels_like=31, feels_like_min=27,
                   feels_like_max=34, morning_temp=28, evening_temp=30,
                   precipitation_probability=5, is_rainy=False),
    "rain": dict(date="2026-04-20", condition="雨", feels_like=20, feels_like_min=17,
                 feels_like_max=23, morning_temp=18, evening_temp=20,
                 precipitation_probability=85, is_rainy=True),
    "cold": dict(date="2026-01-20", condition="晴", feels_like=7, feels_like_min=3,
                 feels_like_max=12, morning_temp=5, evening_temp=8,
                 precipitation_probability=10, is_rainy=False),
    "windy": dict(date="2026-11-20", condition="多云", feels_like=20, feels_like_min=14,
                  feels_like_max=25, morning_temp=15, evening_temp=20,
                  precipitation_probability=20, is_rainy=False),
}


def wardrobe_item(item_id: int, name: str, category: str, layer: str, seasons: list[str],
                  styles: list[str], usages: list[str], color: str,
                  rain_safe: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        id=item_id, name=name, category=category, layer_role=layer,
        season_tags=seasons, style_tags=styles, usage_tags=usages, color=color,
        formality=3, favorite_score=3, rain_safe=rain_safe, image_path=f"/uploads/golden-{item_id}.png",
        metadata_json={},
    )


FULL = [
    wardrobe_item(1, "白色基础T恤", "top", "base", ["春", "夏", "秋"], ["简约", "休闲"], ["日常", "上课"], "白色"),
    wardrobe_item(2, "蓝色通勤衬衫", "top", "base", ["春", "秋"], ["正式", "商务"], ["通勤"], "蓝色"),
    wardrobe_item(3, "黑色无袖上衣", "top", "base", ["夏"], ["街头"], ["日常"], "黑色"),
    wardrobe_item(4, "灰色薄开衫", "top", "mid", ["春", "秋"], ["简约"], ["日常", "通勤"], "灰色"),
    wardrobe_item(5, "军绿色夹克", "top", "outer", ["春", "秋"], ["休闲", "街头"], ["日常", "上课"], "军绿色"),
    wardrobe_item(6, "海军蓝外套", "top", "outer", ["秋", "冬"], ["正式", "优雅"], ["约会", "通勤"], "海军蓝"),
    wardrobe_item(7, "灰色直筒裤", "bottom", "bottom", ["春", "夏", "秋"], ["休闲"], ["日常", "上课"], "灰色"),
    wardrobe_item(8, "黑色半身裙", "bottom", "bottom", ["春", "夏", "秋"], ["优雅", "正式"], ["约会"], "黑色"),
    wardrobe_item(9, "蓝色牛仔裤", "bottom", "bottom", ["春", "夏", "秋", "冬"], ["休闲"], ["旅行"], "蓝色"),
    wardrobe_item(10, "白色网面运动鞋", "shoes", "shoes", ["春", "夏", "秋"], ["休闲"], ["日常"], "白色"),
    wardrobe_item(11, "黑色防泼水皮鞋", "shoes", "shoes", ["春", "夏", "秋", "冬"], ["通勤"], ["通勤"], "黑色", True),
    wardrobe_item(12, "棕色防滑短靴", "shoes", "shoes", ["秋", "冬"], ["简约"], ["旅行"], "棕色", True),
]

PROFILES = {
    "standard": dict(id=1, explicit_style=None, learned_style_weights={}, measurements_consent=False),
    "shorts": dict(id=1, explicit_style="简约", learned_style_weights={"简约": .8}, height_cm=158,
                   weight_kg=50, waist_cm=66, hip_cm=90, shoe_size=36, measurements_consent=True),
    "tall": dict(id=1, explicit_style="休闲", learned_style_weights={"休闲": .8}, height_cm=185,
                 weight_kg=82, bust_cm=104, waist_cm=84, hip_cm=102, shoe_size=44,
                 measurements_consent=True),
}


def variants(wardrobe: str) -> list[SimpleNamespace]:
    if wardrobe == "no_outer":
        return [i for i in FULL if i.layer_role != "outer"]
    if wardrobe == "no_shoes":
        return [i for i in FULL if i.layer_role != "shoes"]
    if wardrobe == "sparse":
        return [i for i in FULL if i.id in {1, 7, 10}]
    return FULL


def make_cases() -> list[dict[str, Any]]:
    goals = {"日常": "明天上课穿什么？", "通勤": "明天通勤上班穿什么？",
             "约会": "明天约会穿什么？", "旅行": "明天旅行穿什么？"}
    cases = []
    for weather in WEATHERS:
        for goal, message in goals.items():
            cases.append(dict(message=message, weather=weather, goal=goal, wardrobe="full",
                              profile="standard", previous=None, multiturn=False))
    follow = [
        ("我不想穿运动鞋。", "spring", "日常"), ("加入衣柜里的外套。", "windy", "日常"),
        ("换一个方案，不要网面鞋。", "rain", "通勤"), ("第二套没有鞋子，请补上鞋子。", "spring", "日常"),
        ("想穿得正式优雅一点。", "spring", "约会"), ("早晚温差大，需要叠穿。", "cold", "通勤"),
        ("今天很热，只穿短袖方案。", "summer", "日常"), ("下雨天不要推荐会湿的鞋。", "rain", "旅行"),
        ("旅行走路多，想穿舒服一点。", "windy", "旅行"), ("约会不要运动风。", "spring", "约会"),
    ]
    for message, weather, goal in follow:
        cases.append(dict(message=message, weather=weather, goal=goal, wardrobe="full",
                          profile="standard", previous={"goal": goal}, multiturn=True))
    sparse = [
        ("明天上课穿什么？", "windy", "no_outer", "日常"), ("明天通勤穿什么？", "rain", "no_shoes", "通勤"),
        ("下雨天旅行穿什么？", "rain", "no_shoes", "旅行"), ("今天约会穿什么？", "spring", "no_outer", "约会"),
        ("今天上课穿什么？", "summer", "sparse", "日常"), ("明天上班穿什么？", "cold", "no_outer", "通勤"),
        ("明天旅行穿什么？", "windy", "no_shoes", "旅行"), ("雨天还要穿外套吗？", "rain", "no_outer", "日常"),
        ("今天很热，想清爽一点。", "summer", "sparse", "日常"), ("早晚冷，想叠穿。", "cold", "full", "通勤"),
    ]
    for message, weather, wardrobe, goal in sparse:
        cases.append(dict(message=message, weather=weather, goal=goal, wardrobe=wardrobe,
                          profile="standard", previous=None, multiturn=False))
    profile_cases = [
        ("明天约会穿什么？", "spring", "shorts", "约会"), ("明天通勤穿什么？", "spring", "tall", "通勤"),
        ("明天旅行穿什么？", "summer", "shorts", "旅行"), ("明天上课穿什么？", "rain", "tall", "日常"),
        ("想穿简约一点。", "windy", "shorts", "日常"), ("想穿休闲一点。", "cold", "tall", "通勤"),
        ("请加入外套。", "spring", "shorts", "日常"), ("不要运动鞋。", "summer", "tall", "旅行"),
        ("下雨需要防水鞋。", "rain", "shorts", "通勤"), ("正式场合怎么穿？", "spring", "tall", "约会"),
    ]
    for message, weather, profile, goal in profile_cases:
        cases.append(dict(message=message, weather=weather, goal=goal, wardrobe="full",
                          profile=profile, previous=None, multiturn=False))
    for index, case in enumerate(cases, 1):
        case["id"] = f"golden-{index:02d}"
    return cases


def actual_user_acceptance() -> float | None:
    try:
        import psycopg
        from app.core.config import get_settings

        url = get_settings().database_url.replace(
            "postgresql+asyncpg://",
            "postgresql://",
        )
        with psycopg.connect(url, connect_timeout=2) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE action = 'liked'),
                    COUNT(*) FILTER (WHERE action IN ('liked', 'rejected'))
                FROM feedback
                WHERE outfit_id IN ('outfit-1', 'outfit-2')
                """
            ).fetchone()
        return round(row[0] / row[1], 4) if row[1] else None
    except Exception:
        return None


def item_payload(items: list[SimpleNamespace]) -> list[dict[str, Any]]:
    return [{"id": i.id, "name": i.name, "category": i.category, "layer_role": i.layer_role,
             "description": "", "season_tags": i.season_tags, "style_tags": i.style_tags}
            for i in items]


async def run_case(case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    started = time.perf_counter()
    weather = dict(WEATHERS[case["weather"]])
    profile = dict(PROFILES[case["profile"]])
    items = variants(case["wardrobe"])
    rule = build_rule_request(case["message"], item_payload(items), case["previous"])
    temp = build_temperature_profile(float(weather["feels_like"]),
                                     feel_min=weather["feels_like_min"],
                                     feel_max=weather["feels_like_max"])
    request = {"profile_id": 1, "goal": rule["goal"], "style_override": rule["style_override"],
               "location": "广州", "target_date": weather["date"],
               "exclude_item_ids": rule["exclude_item_ids"],
               "required_slots": rule["required_slots"], "top_k": 5, "max_outfits": 3}
    state = {"profile": profile, "profile_object": profile, "request": request,
             "wardrobe_objects": items, "weather": weather, "temperature_profile": temp,
             "preferred_styles": {rule["style_override"]} if rule["style_override"] else {"休闲"},
             "trace": {}}
    state.update(await score_candidates(state))
    state.update(await compose_outfits(state))
    state.update(await validate_constraints(state))
    latency = (time.perf_counter() - started) * 1000

    candidates = state["candidate_details"]
    usable = {slot for slot in ("base", "mid", "outer", "bottom", "shoes")
              if any(not c.get("excluded") and c.get("score", 0) > 0 for c in candidates[slot])}
    mandatory = ({"base", "bottom", "shoes"} | set(temp["layers"]) | set(rule["required_slots"])) & usable
    outfits = state.get("outfits", [])
    excluded = set(rule["exclude_item_ids"])
    rain = is_rainy_weather(weather)
    unsafe_ids = {i.id for i in items if i.layer_role == "shoes" and not i.rain_safe}
    signatures = [tuple(sorted((p["layer"], p["item_id"]) for p in o["parts"])) for o in outfits]
    case_slots = True
    case_exclusions = True
    case_weather = True
    case_style = True
    first_two = 0
    for outfit in outfits:
        layers = {p["layer"] for p in outfit["parts"]}
        ids = {p["item_id"] for p in outfit["parts"]}
        ok = mandatory <= layers and not (ids & excluded)
        case_slots &= mandatory <= layers
        case_exclusions &= not bool(ids & excluded)
        case_weather &= not (rain and bool(ids & unsafe_ids))
        if rule["style_override"]:
            case_style &= any(rule["style_override"] in (p.get("style_tags") or [])
                              for p in outfit["parts"])
        first_two += int(ok and not (rain and bool(ids & unsafe_ids)))
    if rule["style_override"] and not outfits:
        case_style = False
    duplicate_count = len(signatures) - len(set(signatures))
    case_result = {
        "id": case["id"], "latency_ms": round(latency, 2),
        "slots_ok": case_slots, "exclusions_ok": case_exclusions,
        "weather_ok": case_weather, "style_ok": case_style,
        "outfits": len(outfits), "duplicate_rate": duplicate_count / max(len(outfits), 1),
        "first_two_complete": first_two >= min(2, len(outfits)) if outfits else False,
        "multi_turn_ok": (case_slots and case_exclusions) if case["multiturn"] else None,
        "purchase_categories": [s["category"] for s in state.get("purchase_suggestions", [])],
    }
    return case, case_result


async def evaluate() -> dict[str, Any]:
    cases = make_cases()
    results = []
    for case in cases:
        _, result = await run_case(case)
        results.append(result)
    applicable_multi = [r for r in results if r["multi_turn_ok"] is not None]
    metrics = {
        "case_count": len(results),
        "slot_completeness": sum(r["slots_ok"] for r in results) / len(results),
        "exclusion_adherence": sum(r["exclusions_ok"] for r in results) / len(results),
        "weather_rule_adherence": sum(r["weather_ok"] for r in results) / len(results),
        "style_consistency": sum(r["style_ok"] for r in results) / len(results),
        "multi_turn_correction": sum(r["multi_turn_ok"] for r in applicable_multi) / max(len(applicable_multi), 1),
        "duplicate_rate": statistics.mean(r["duplicate_rate"] for r in results),
        "avg_latency_ms": statistics.mean(r["latency_ms"] for r in results),
        "first_two_user_acceptance_proxy": sum(r["first_two_complete"] for r in results) / len(results),
        "user_acceptance_rate": actual_user_acceptance(),
    }
    report = {"metrics": metrics, "results": results}
    report_dir = REPORT_DIR
    report_dir.mkdir(exist_ok=True)
    (report_dir / "latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    GOLDEN_CASES_PATH.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN_CASES_PATH.write_text(
        json.dumps({"version": 1, "cases": cases, "weathers": WEATHERS}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> None:
    import asyncio
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(evaluate())
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    if args.strict:
        m = report["metrics"]
        failed = (m["slot_completeness"] < .98 or m["exclusion_adherence"] < 1
                  or m["weather_rule_adherence"] < 1 or m["style_consistency"] < .85
                  or m["multi_turn_correction"] < .9 or m["duplicate_rate"] > .05)
        if failed:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
