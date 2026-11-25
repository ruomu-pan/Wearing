import unittest
from types import SimpleNamespace

from app.services.scoring import goal_match_score, is_temperature_compatible, style_match_score


def make_item(**kwargs):
    defaults = {
        "category": "top",
        "name": "测试衣物",
        "style_tags": [],
        "season_tags": [],
        "usage_tags": [],
        "color": "中性色",
        "formality": 2,
        "layer_role": "base",
        "image_path": None,
        "metadata_json": {},
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


class ScoringTests(unittest.TestCase):
    def test_empty_season_tags_are_not_compatible(self):
        item = make_item(season_tags=[])
        self.assertFalse(is_temperature_compatible(item, ["冬"]))

    def test_autumn_item_passes_autumn_profile(self):
        item = make_item(season_tags=["秋"])
        self.assertTrue(is_temperature_compatible(item, ["秋", "冬"]))

    def test_noncanonical_season_tags_are_normalized(self):
        item = make_item(season_tags=["春季", "初冬"])
        self.assertTrue(is_temperature_compatible(item, ["春", "秋"]))
        self.assertTrue(is_temperature_compatible(item, ["冬"]))

    def test_goal_match_rewards_commute(self):
        item = make_item(usage_tags=["通勤"])
        self.assertEqual(goal_match_score(item, "通勤"), 5.0)

    def test_style_match_rewards_preferred_style(self):
        item = make_item(style_tags=["简约", "通勤"])
        self.assertGreater(style_match_score(item, {"简约"}), 0)


if __name__ == "__main__":
    unittest.main()
