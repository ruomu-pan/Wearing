import unittest
from datetime import date, timedelta
from types import SimpleNamespace

from app.agent.graph import _has_usable_candidate, _pick_candidate
from app.api.wardrobe import _canonical_seasons
from app.domain.schemas import ClothingVisionResult, ProfileUpdate
from app.services.body_profile import build_purchase_suggestions
from app.services.intent import (
    _coerce_target_date,
    _fallback_exclusions,
    _normalize_goal,
    _required_slots_from_message,
    _style_from_message,
)
from app.services.scoring import score_item, shoe_weather_ineligible
from app.services.weather import build_temperature_profile


def make_shoe(**kwargs):
    defaults = {
        "category": "shoes",
        "name": "白色运动鞋",
        "style_tags": ["休闲"],
        "season_tags": ["秋"],
        "usage_tags": ["日常"],
        "color": "白色",
        "formality": 1,
        "layer_role": "shoes",
        "favorite_score": 3,
        "rain_safe": False,
        "image_path": None,
        "metadata_json": {},
        "id": 10,
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


class InteractionUpdateTests(unittest.TestCase):
    def test_excluding_sneakers_does_not_become_a_sport_style_request(self):
        message = "我不想穿运动鞋。"
        wardrobe = [
            {"id": 1, "name": "Fila 运动鞋", "category": "shoes", "layer_role": "shoes"},
            {"id": 2, "name": "黑色皮鞋", "category": "shoes", "layer_role": "shoes"},
        ]

        self.assertIsNone(_style_from_message(message))
        self.assertEqual(_fallback_exclusions(message, wardrobe), [1])

    def test_rain_probability_penalizes_shoes_without_rain_tag(self):
        candidate = score_item(
            make_shoe(rain_safe=False),
            allowed_seasons=["秋"],
            goal="日常",
            preferred={"休闲"},
            weather={"condition": "多云", "is_rainy": True},
        )

        self.assertEqual(candidate.breakdown["weather"], -3.0)
        self.assertIn("仅作备用", " ".join(candidate.reasons))

    def test_rain_safe_shoe_receives_weather_bonus(self):
        candidate = score_item(
            make_shoe(rain_safe=True),
            allowed_seasons=["秋"],
            goal="日常",
            preferred={"休闲"},
            weather={"condition": "雨", "is_rainy": True},
        )

        self.assertEqual(candidate.breakdown["weather"], 3.0)

    def test_excluded_candidate_is_not_usable(self):
        self.assertFalse(_has_usable_candidate([{"score": 0, "excluded": True}]))
        self.assertTrue(_has_usable_candidate([{"score": 8, "excluded": False}]))

    def test_vision_payload_normalizes_list_color_and_string_tags(self):
        result = ClothingVisionResult(
            category="shoes",
            name="运动鞋",
            style_tags="运动,休闲",
            season_tags="春，秋",
            usage_tags=["上课"],
            color=["米白", "浅蓝"],
            rain_safe="是",
        )

        self.assertEqual(result.color, "米白、浅蓝")
        self.assertEqual(result.style_tags, ["运动", "休闲"])
        self.assertEqual(result.season_tags, ["春", "秋"])
        self.assertTrue(result.rain_safe)

    def test_user_relative_date_overrides_model_hallucination(self):
        result = _coerce_target_date("2026-05-08", "明天上课穿什么？")

        self.assertEqual(result, (date.today() + timedelta(days=1)).isoformat())

    def test_absolute_user_date_is_kept(self):
        result = _coerce_target_date("明天", "2026-11-25 上课穿什么？")

        self.assertEqual(result, "2026-11-25")

    def test_followup_request_forces_outer_slot(self):
        message = "为什么不推荐加入我衣柜里面的外套，那些外套适合这个温度穿"

        self.assertEqual(_required_slots_from_message(message), ["outer"])

    def test_negated_outer_is_not_required(self):
        self.assertNotIn("outer", _required_slots_from_message("我不想穿外套。"))

    def test_replace_mesh_shoes_excludes_shoe_candidates(self):
        wardrobe = [
            {"id": 1, "name": "白色网面运动鞋", "category": "shoes", "layer_role": "shoes"},
            {"id": 2, "name": "黑色皮鞋", "category": "shoes", "layer_role": "shoes"},
        ]

        self.assertEqual(
            _fallback_exclusions("两双鞋子都是网面鞋，你需要换一个方案", wardrobe),
            [1, 2],
        )

    def test_llm_goal_is_canonicalized(self):
        self.assertEqual(_normalize_goal("上课穿搭", "明天上课穿什么？"), "日常")

    def test_mild_weather_requires_outer_layer(self):
        profile = build_temperature_profile(20.9, feel_min=17.9, feel_max=23.9)

        self.assertIn("outer", profile["layers"])
        self.assertIn("春", profile["allowed_seasons"])
        self.assertIn("秋", profile["allowed_seasons"])

    def test_rain_blocks_non_rain_safe_shoe(self):
        shoe = make_shoe(rain_safe=False)

        self.assertTrue(
            shoe_weather_ineligible(
                shoe,
                {"condition": "雨", "precipitation_probability": 35},
            )
        )
        self.assertFalse(
            shoe_weather_ineligible(
                make_shoe(rain_safe=True),
                {"condition": "雨", "precipitation_probability": 35},
            )
        )

    def test_recommendation_always_includes_socks_and_accessory_advice(self):
        suggestions = build_purchase_suggestions(
            missing_categories=["shoes"],
            profile={
                "height_cm": 175,
                "weight_kg": 68,
                "bust_cm": 96,
                "waist_cm": 78,
                "hip_cm": 98,
                "measurements_consent": True,
            },
            preferred_styles={"休闲"},
            weather={"condition": "雨", "precipitation_probability": 35},
            temperature_profile={"layers": ["base", "outer"]},
        )
        by_category = {item["category"]: item for item in suggestions}

        self.assertIn("socks", by_category)
        self.assertIn("accessory", by_category)
        self.assertIn("防水", by_category["shoes"]["reason"])
        self.assertTrue(by_category["shoes"]["color"])
        self.assertIn("style", by_category["shoes"])
        self.assertIn("fit_advice", by_category["shoes"])

    def test_purchase_shoe_advice_uses_saved_shoe_size(self):
        suggestions = build_purchase_suggestions(
            missing_categories=["shoes"],
            profile={
                "shoe_size": 38.5,
                "shoe_size_system": "EU",
                "measurements_consent": False,
            },
            preferred_styles={"休闲"},
            wardrobe_styles={"基础", "复古"},
            wardrobe_colors={"白色", "军绿色"},
        )
        shoes = next(item for item in suggestions if item["category"] == "shoes")

        self.assertIn("38.5", shoes["body_advice"])
        self.assertIn("历史风格偏好", shoes["reason"])
        self.assertTrue(shoes["title"])
        self.assertTrue(shoes["style"])
        self.assertTrue(shoes["color"])

    def test_profile_update_accepts_shoe_size(self):
        payload = ProfileUpdate(shoe_size=39.5, shoe_size_system="eu")

        self.assertEqual(payload.shoe_size, 39.5)
        self.assertEqual(payload.shoe_size_system, "eu")

    def test_second_outfit_can_reuse_a_shoe_slot(self):
        candidates = [
            {"item_id": 1, "score": 9, "excluded": False, "name": "鞋 1"},
            {"item_id": 2, "score": 8, "excluded": False, "name": "鞋 2"},
        ]

        self.assertEqual(_pick_candidate(candidates, 5, 0)["item_id"], 1)
        self.assertEqual(_pick_candidate(candidates, 5, 1)["item_id"], 2)

    def test_followup_about_missing_shoes_requires_shoe_slot(self):
        self.assertIn(
            "shoes",
            _required_slots_from_message("方案2没有鞋子，帮我补上"),
        )

    def test_noncanonical_season_tags_can_be_removed_one_by_one(self):
        self.assertEqual(_canonical_seasons(["春季", "秋季"]), ["春", "秋"])
        self.assertEqual(_canonical_seasons(["春秋", "初冬"]), ["春", "秋", "冬"])
        self.assertEqual(_canonical_seasons(["四季"]), ["春", "夏", "秋", "冬"])


if __name__ == "__main__":
    unittest.main()
