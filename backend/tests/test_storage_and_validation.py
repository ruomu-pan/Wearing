import tempfile
import unittest
from pathlib import Path

from app.agent.graph import validate_constraints
from app.core.config import Settings
from app.services.storage import LocalStorage


class StorageTests(unittest.TestCase):
    def test_local_storage_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = LocalStorage(Path(directory))
            path = storage.save(b"image-bytes", "image/png")

            self.assertTrue(path.startswith("/uploads/"))
            self.assertEqual(storage.read(path), b"image-bytes")
            storage.delete(path)
            self.assertFalse((Path(directory) / path.removeprefix("/uploads/")).exists())

    def test_managed_postgres_urls_are_normalized_for_asyncpg(self):
        for prefix in ("postgres://", "postgresql://"):
            settings = Settings(
                _env_file=None,
                database_url=f"{prefix}user:password@db.example.com:5432/wardrobe",
            )
            self.assertTrue(settings.database_url.startswith("postgresql+asyncpg://"))


class ConstraintValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_outfit_is_removed_and_valid_outfit_kept(self):
        candidates = {
            "base": [{"item_id": 1, "score": 8, "excluded": False}],
            "bottom": [{"item_id": 2, "score": 8, "excluded": False}],
            "shoes": [
                {"item_id": 3, "score": 8, "excluded": False, "rain_safe": True}
            ],
            "mid": [],
            "outer": [],
        }
        state = {
            "candidate_details": candidates,
            "weather": {"condition": "雨", "is_rainy": True},
            "temperature_profile": {"layers": ["base"]},
            "request": {"exclude_item_ids": [9], "required_slots": []},
            "outfits": [
                {
                    "outfit_id": "valid",
                    "parts": [
                        {"layer": "base", "item_id": 1},
                        {"layer": "bottom", "item_id": 2},
                        {"layer": "shoes", "item_id": 3},
                    ],
                },
                {
                    "outfit_id": "missing-shoes",
                    "parts": [
                        {"layer": "base", "item_id": 1},
                        {"layer": "bottom", "item_id": 2},
                    ],
                },
            ],
            "trace": {},
        }

        result = await validate_constraints(state)

        self.assertEqual([outfit["outfit_id"] for outfit in result["outfits"]], ["valid"])
        self.assertTrue(result["constraint_violations"])


if __name__ == "__main__":
    unittest.main()
