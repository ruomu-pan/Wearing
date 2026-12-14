import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch


if not os.environ.get("DATABASE_URL", "").startswith("sqlite"):
    _tmp = Path(tempfile.mkdtemp(prefix="aiwardrobe-runtime-"))
    os.environ["DATABASE_URL"] = (
        f"sqlite+aiosqlite:///{(_tmp / 'runtime.db').as_posix()}"
    )
    os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
    os.environ["JWT_SECRET"] = (
        "runtime-test-secret-that-is-at-least-32-bytes"
    )
    os.environ["EMBEDDING_PROVIDER"] = "hash"
    os.environ["EMBEDDING_MODEL"] = "test-hash-512"
    os.environ["EMBEDDING_DIMENSIONS"] = "512"

from fastapi.testclient import TestClient

from app.agent.memory.context import estimate_tokens, prepare_context
from app.agent.graph import serialize_wardrobe_item
from app.agent.state import AgentState
from app.agent.tool_runtime.registry import (
    planner_tool_names,
    planner_tool_schemas,
)
from app.db.models import naive_utcnow, utcnow
from app.main import app
from app.services.llm import LLMService


WEATHER = {
    "date": "2026-12-15",
    "condition": "多云",
    "feels_like": 20,
    "feels_like_min": 17,
    "feels_like_max": 23,
    "morning_temp": 17,
    "evening_temp": 21,
    "precipitation_probability": 10,
    "is_rainy": False,
    "is_simulated": True,
    "tips": [],
}


class ContextEngineeringTests(unittest.TestCase):
    def test_wardrobe_snapshot_preserves_metadata_for_scoring(self):
        from types import SimpleNamespace

        snapshot = serialize_wardrobe_item(
            SimpleNamespace(
                id=1,
                profile_id=1,
                category="top",
                name="衬衫",
                style_tags=["简约"],
                season_tags=["秋"],
                usage_tags=["通勤"],
                color="白色",
                formality=3,
                layer_role="base",
                favorite_score=3,
                rain_safe=False,
                image_path=None,
                metadata_json={"description": "测试衬衫"},
            )
        )
        self.assertEqual(
            snapshot["metadata_json"]["description"],
            "测试衬衫",
        )

    def test_legacy_and_runtime_timestamp_helpers_have_expected_timezone(self):
        self.assertIsNone(naive_utcnow().tzinfo)
        self.assertIsNotNone(utcnow().tzinfo)

    def test_context_compresses_history_and_preserves_pinned_constraints(self):
        messages = [
            {
                "id": index,
                "role": "user" if index % 2 else "assistant",
                "content": f"第 {index} 轮对话：保持简约通勤风格。",
            }
            for index in range(1, 15)
        ]
        prepared = prepare_context(
            messages=messages,
            existing_summary={},
            long_term_memories=[
                {
                    "kind": "preference",
                    "key": "explicit_style",
                    "text": "用户明确偏好简约",
                    "confidence": 1.0,
                }
            ],
            current_request={
                "goal": "通勤",
                "style_override": "简约",
                "target_date": "2026-12-15",
                "exclude_item_ids": [7, 9],
                "required_slots": ["outer"],
            },
        )
        self.assertTrue(prepared.manifest["compressed"])
        self.assertLessEqual(
            len(prepared.dialogue_context),
            8,
        )
        self.assertEqual(
            prepared.memory_summary["pinned_constraints"][
                "exclude_item_ids"
            ],
            [7, 9],
        )
        self.assertIn(
            "第 1 轮",
            prepared.memory_summary["summary"],
        )
        self.assertGreater(estimate_tokens("通勤简约"), 0)

    def test_graph_state_type_does_not_declare_runtime_objects(self):
        annotations = AgentState.__annotations__
        self.assertNotIn("session", annotations)
        self.assertNotIn("profile_object", annotations)
        self.assertNotIn("wardrobe_objects", annotations)
        self.assertIn("wardrobe_snapshot", annotations)


class ToolRegistryTests(unittest.TestCase):
    def test_tools_have_permissions_and_write_tool_is_not_planner_visible(self):
        names = planner_tool_names()
        self.assertIn("get_user_context", names)
        self.assertIn("get_recommendation_history", names)
        self.assertIn("check_outfit_constraints", names)
        self.assertNotIn("save_outfit_to_favorites", names)
        schemas = planner_tool_schemas()
        self.assertFalse(
            schemas["get_user_context"]["side_effect"]
        )
        self.assertEqual(
            schemas["search_wardrobe"]["permission"],
            "wardrobe.read.own",
        )


class ConversationCheckpointIntegrationTests(unittest.TestCase):
    def test_threads_checkpoint_idempotency_followup_and_cleanup(self):
        email = f"runtime-{uuid.uuid4().hex}@example.com"
        other_email = f"other-{uuid.uuid4().hex}@example.com"
        with (
            patch(
                "app.agent.context_graph.get_weather",
                new=AsyncMock(return_value=WEATHER),
            ),
            patch(
                "app.agent.tools.get_weather",
                new=AsyncMock(return_value=WEATHER),
            ),
            patch(
                "app.services.llm.LLMService.complete_json",
                new=AsyncMock(
                    side_effect=RuntimeError("llm disabled")
                ),
            ),
        ):
            with TestClient(app) as client:
                registered = client.post(
                    "/api/auth/register",
                    json={
                        "email": email,
                        "password": "strong-password-123",
                        "nickname": "运行时测试",
                    },
                )
                self.assertEqual(registered.status_code, 201)
                empty_thread = client.post(
                    "/api/conversations"
                )
                self.assertEqual(
                    empty_thread.status_code,
                    201,
                    empty_thread.text,
                )
                self.assertEqual(
                    client.delete(
                        f"/api/conversations/"
                        f"{empty_thread.json()['id']}"
                    ).status_code,
                    200,
                )
                items = [
                    {
                        "category": "top",
                        "name": "白色衬衫",
                        "style_tags": ["简约", "通勤"],
                        "season_tags": ["春", "秋", "冬"],
                        "usage_tags": ["通勤", "日常"],
                        "color": "白色",
                        "formality": 3,
                        "layer_role": "base",
                        "favorite_score": 4,
                        "rain_safe": False,
                    },
                    {
                        "category": "bottom",
                        "name": "灰色长裤",
                        "style_tags": ["简约"],
                        "season_tags": ["春", "秋", "冬"],
                        "usage_tags": ["通勤", "日常"],
                        "color": "灰色",
                        "formality": 3,
                        "layer_role": "bottom",
                        "favorite_score": 3,
                        "rain_safe": False,
                    },
                    {
                        "category": "shoes",
                        "name": "黑色乐福鞋",
                        "style_tags": ["简约"],
                        "season_tags": ["春", "秋", "冬"],
                        "usage_tags": ["通勤", "日常"],
                        "color": "黑色",
                        "formality": 3,
                        "layer_role": "shoes",
                        "favorite_score": 3,
                        "rain_safe": True,
                    },
                ]
                for item in items:
                    response = client.post(
                        "/api/wardrobe",
                        json=item,
                    )
                    self.assertEqual(response.status_code, 200)

                first = client.post(
                    "/api/chat/recommendation",
                    json={
                        "message": "明天通勤想简约一点",
                        "client_message_id": "client-1",
                    },
                )
                self.assertEqual(
                    first.status_code,
                    200,
                    first.text,
                )
                first_data = first.json()
                thread_id = first_data["thread_id"]
                run_id = first_data["run_id"]
                self.assertTrue(thread_id)
                self.assertTrue(run_id)

                replay = client.post(
                    "/api/chat/recommendation",
                    json={
                        "thread_id": thread_id,
                        "message": "明天通勤想简约一点",
                        "client_message_id": "client-1",
                    },
                )
                self.assertEqual(replay.status_code, 200)
                self.assertEqual(
                    replay.json()["run_id"],
                    run_id,
                )

                followup = client.post(
                    "/api/chat/recommendation",
                    json={
                        "thread_id": thread_id,
                        "message": "我还是想简约一点",
                        "client_message_id": "client-2",
                    },
                )
                self.assertEqual(
                    followup.status_code,
                    200,
                    followup.text,
                )
                self.assertEqual(
                    followup.json()["thread_id"],
                    thread_id,
                )
                for index in range(3, 6):
                    continued = client.post(
                        "/api/chat/recommendation",
                        json={
                            "thread_id": thread_id,
                            "message": (
                                f"继续调整第 {index} 版，保持简约"
                            ),
                            "client_message_id": (
                                f"client-{index}"
                            ),
                        },
                    )
                    self.assertEqual(
                        continued.status_code,
                        200,
                        continued.text,
                    )
                self.assertTrue(
                    continued.json()["context_manifest"][
                        "compressed"
                    ]
                )

                detail = client.get(
                    f"/api/conversations/{thread_id}"
                )
                self.assertEqual(detail.status_code, 200)
                body = detail.json()
                self.assertEqual(len(body["messages"]), 10)
                self.assertEqual(len(body["runs"]), 5)
                self.assertGreaterEqual(
                    body["thread"]["summary_version"],
                    1,
                )
                self.assertGreater(
                    len(body["tool_executions"]),
                    0,
                )
                self.assertTrue(
                    all(
                        run["status"] == "completed"
                        for run in body["runs"]
                    )
                )

                memories = client.get("/api/memories")
                self.assertEqual(memories.status_code, 200)
                self.assertTrue(
                    any(
                        item["key"] == "explicit_style"
                        for item in memories.json()
                    )
                )

                # Another user cannot read or delete this conversation.
                client.post("/api/auth/logout")
                client.post(
                    "/api/auth/register",
                    json={
                        "email": other_email,
                        "password": "strong-password-123",
                        "nickname": "其他用户",
                    },
                )
                forbidden = client.get(
                    f"/api/conversations/{thread_id}"
                )
                self.assertEqual(forbidden.status_code, 404)
                client.post("/api/auth/logout")
                client.post(
                    "/api/auth/login",
                    json={
                        "email": email,
                        "password": "strong-password-123",
                    },
                )
                deleted = client.delete(
                    f"/api/conversations/{thread_id}"
                )
                self.assertEqual(deleted.status_code, 200)
                self.assertEqual(
                    client.get(
                        f"/api/conversations/{thread_id}"
                    ).status_code,
                    404,
                )
                client.delete("/api/profiles/me")


if __name__ == "__main__":
    unittest.main()
