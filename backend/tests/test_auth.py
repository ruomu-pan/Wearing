import os
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

TEST_TMP = Path(tempfile.mkdtemp(prefix="aiwardrobe-auth-"))
TEST_DB = TEST_TMP / "test_auth.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["UPLOAD_DIR"] = str(TEST_TMP / "uploads")
os.environ["JWT_SECRET"] = "test-only-secret-that-is-at-least-32-bytes"
os.environ["EMBEDDING_PROVIDER"] = "hash"
os.environ["EMBEDDING_MODEL"] = "test-hash-512"
os.environ["EMBEDDING_DIMENSIONS"] = "512"

from fastapi.testclient import TestClient

from app.main import app


class AuthTests(unittest.TestCase):
    def test_auth_isolation_and_current_user_scoping(self):
        email = f"test-{uuid.uuid4().hex}@example.com"
        with TestClient(app) as client:
            connection = sqlite3.connect(TEST_DB)
            cursor = connection.execute(
                """
                INSERT INTO user_profiles
                    (nickname, measurements_consent, learned_style_weights, created_at)
                VALUES (?, 0, '{}', datetime('now'))
                """,
                ("旧衣柜用户",),
            )
            legacy_id = cursor.lastrowid
            connection.commit()
            connection.close()
            self.assertEqual(client.get("/api/wardrobe").status_code, 401)
            registered = client.post(
                "/api/auth/register",
                json={
                    "email": email,
                    "password": "strong-password-123",
                    "nickname": "测试用户",
                },
            )
            self.assertEqual(registered.status_code, 201)
            profile_id = registered.json()["profile"]["id"]
            self.assertEqual(profile_id, legacy_id)
            self.assertEqual(registered.json()["profile"]["nickname"], "旧衣柜用户")
            self.assertEqual(client.get("/api/auth/me").status_code, 200)

            created = client.post(
                "/api/wardrobe",
                json={
                    "category": "top",
                    "name": "认证测试内搭",
                    "style_tags": ["简约"],
                    "season_tags": ["春"],
                    "usage_tags": ["日常"],
                    "color": "白色",
                    "formality": 2,
                    "layer_role": "base",
                    "favorite_score": 3,
                    "rain_safe": False,
                    "image_path": None,
                    "metadata_json": {},
                },
            )
            self.assertEqual(created.status_code, 200)
            self.assertEqual(client.get("/api/wardrobe").json()[0]["profile_id"], profile_id)

            self.assertEqual(client.post("/api/auth/logout").status_code, 200)
            self.assertEqual(client.get("/api/wardrobe").status_code, 401)

            logged_in = client.post(
                "/api/auth/login",
                json={"email": email, "password": "strong-password-123"},
            )
            self.assertEqual(logged_in.status_code, 200)
            self.assertEqual(client.delete("/api/profiles/me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
