import unittest

from app.services.layering import layer_slots


class LayeringTests(unittest.TestCase):
    def test_cold_weather_includes_three_top_layers(self):
        slots = layer_slots(
            {"label": "寒冷", "allowed_seasons": ["冬"], "layers": ["base", "mid", "outer"]}
        )
        self.assertIn("outer", slots)
        self.assertIn("mid", slots)
        self.assertIn("base", slots)

    def test_hot_weather_has_only_base(self):
        slots = layer_slots({"label": "炎热", "allowed_seasons": ["夏"], "layers": ["base"]})
        self.assertNotIn("outer", slots)
        self.assertNotIn("mid", slots)


if __name__ == "__main__":
    unittest.main()
