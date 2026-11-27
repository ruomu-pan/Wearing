import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage
from langchain_core.messages import HumanMessage
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agent.context import AgentContext
from app.agent.context_graph import context_agent, route_after_planner
from app.agent.graph import (
    explain_outfits,
    route_after_validation,
    run_outfit_agent,
)
from app.db.base import Base
from app.db.models import KnowledgeChunk
from app.services.embedding import hash_embedding
from app.services.rag import reciprocal_rank_fusion, seed_knowledge
from evaluation.rag_metrics import (
    citation_metrics,
    recall_at_k,
    reciprocal_rank,
)


class ToolRoutingTests(unittest.TestCase):
    def test_tool_loop_routes_back_to_tools(self):
        state = {
            "tool_rounds": 1,
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "lookup_weather",
                            "args": {"location": "广州"},
                            "id": "call-1",
                            "type": "tool_call",
                        }
                    ],
                )
            ],
        }
        self.assertEqual(route_after_planner(state), "tools")

    def test_tool_loop_stops_at_round_limit(self):
        state = {
            "tool_rounds": 3,
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "lookup_weather",
                            "args": {"location": "广州"},
                            "id": "call-1",
                            "type": "tool_call",
                        }
                    ],
                )
            ],
        }
        self.assertEqual(route_after_planner(state), "finalize_context")

    def test_tool_loop_finishes_without_tool_calls(self):
        state = {
            "tool_rounds": 1,
            "messages": [AIMessage(content="上下文已足够")],
        }
        self.assertEqual(route_after_planner(state), "finalize_context")


class ConstraintRoutingTests(unittest.TestCase):
    def test_valid_outfit_routes_to_explanation(self):
        self.assertEqual(
            route_after_validation(
                {"outfits": [{"outfit_id": "outfit-1"}], "repair_rounds": 0}
            ),
            "explain",
        )

    def test_violation_routes_to_repair_until_limit(self):
        state = {
            "outfits": [],
            "constraint_violations": ["outfit-1:missing_required_slots:shoes"],
            "repair_rounds": 1,
        }
        self.assertEqual(route_after_validation(state), "repair")
        state["repair_rounds"] = 2
        self.assertEqual(route_after_validation(state), "purchase")

    def test_no_outfits_routes_to_purchase(self):
        self.assertEqual(
            route_after_validation(
                {"outfits": [], "constraint_violations": [], "repair_rounds": 0}
            ),
            "purchase",
        )


class RagMetricTests(unittest.TestCase):
    def test_hybrid_rrf_merges_two_rankings(self):
        fused = reciprocal_rank_fusion([1, 2, 3], [3, 2, 4])

        self.assertEqual(set(fused), {1, 2, 3, 4})
        self.assertLess(fused.index(2), fused.index(1))

    def test_recall_and_mrr(self):
        relevant = {2, 4}
        retrieved = [2, 7, 4]

        self.assertEqual(recall_at_k(retrieved, relevant, 2), 0.5)
        self.assertEqual(recall_at_k(retrieved, relevant, 3), 1.0)
        self.assertEqual(reciprocal_rank(retrieved, relevant), 1.0)

    def test_citation_coverage_and_precision(self):
        metrics = citation_metrics(
            [
                {
                    "required": True,
                    "retrieved_ids": [1, 2],
                    "valid_ids": [1],
                    "cited_ids": [1],
                },
                {
                    "required": True,
                    "retrieved_ids": [3],
                    "valid_ids": [3],
                    "cited_ids": [3, 99],
                },
            ]
        )

        self.assertEqual(metrics["citation_coverage"], 1.0)
        self.assertEqual(metrics["citation_precision"], 2 / 3)
        self.assertEqual(metrics["hallucinated_citation_rate"], 1 / 3)

    def test_hash_embedding_has_configured_dimension(self):
        vector = hash_embedding("通勤简约叠穿", 512)

        self.assertEqual(len(vector), 512)
        self.assertAlmostEqual(
            sum(value * value for value in vector),
            1.0,
            places=6,
        )

    def test_postgres_vector_distance_uses_pgvector_operator(self):
        statement = (
            select(
                KnowledgeChunk.id,
                KnowledgeChunk.embedding_v2.cosine_distance([0.1] * 512),
            )
            .order_by(
                KnowledgeChunk.embedding_v2.cosine_distance([0.1] * 512)
            )
            .limit(4)
        )
        sql = str(statement.compile(dialect=postgresql.dialect()))

        self.assertIn("<=>", sql)

    def test_postgres_knowledge_table_uses_vector_column(self):
        ddl = str(
            CreateTable(KnowledgeChunk.__table__).compile(
                dialect=postgresql.dialect()
            )
        )

        self.assertIn("embedding_v2 VECTOR(512)", ddl)


class AgentGraphExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_explanation_filters_citations_outside_retrieved_chunks(self):
        state = {
            "outfits": [
                {
                    "outfit_id": "outfit-1",
                    "parts": [{"item_name": "白色内搭"}],
                }
            ],
            "profile": {"explicit_style": None},
            "request": {"goal": "通勤", "top_k": 5},
            "preferred_styles": {"简约"},
            "temperature_profile": {"label": "微凉"},
            "weather": {"tips": []},
            "rag_sources": [
                {
                    "chunk_id": 1,
                    "title": "秋冬叠穿",
                    "content": "采用外层、中层和基础层。",
                    "source": "style_knowledge.md",
                }
            ],
            "candidate_details": {"base": [], "mid": [], "outer": [],
                                  "bottom": [], "shoes": [], "accessory": []},
        }
        model_response = {
            "outfits": [
                {
                    "outfit_id": "outfit-1",
                    "explanation": "用三层叠穿兼顾温差。",
                    "citations": [
                        {"chunk_id": 1, "claim": "三层叠穿"},
                        {"chunk_id": 99, "claim": "不存在的知识"},
                    ],
                }
            ]
        }

        with patch(
            "app.agent.graph.LLMService.complete_json",
            new=AsyncMock(return_value=model_response),
        ):
            result = await explain_outfits(state)

        citations = result["outfits"][0]["citations"]
        self.assertEqual([citation["chunk_id"] for citation in citations], [1])

    async def test_context_tool_loop_executes_weather_and_rag_tools(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            engine = create_async_engine(
                f"sqlite+aiosqlite:///{(Path(directory) / 'rag.db').as_posix()}"
            )
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            session_factory = async_sessionmaker(engine, expire_on_commit=False)

            async with session_factory() as session:
                await seed_knowledge(session)
                request = {
                    "profile_id": 1,
                    "location": "广州",
                    "goal": "通勤",
                    "style_override": "简约",
                    "target_date": "2026-11-25",
                }
                initial = {
                    "messages": [HumanMessage(content="明天通勤怎么穿")],
                    "profile": {"id": 1, "explicit_style": "简约"},
                    "request": request,
                    "wardrobe_objects": [],
                    "session": session,
                    "tool_rounds": 0,
                    "trace": {},
                }
                weather = {
                    "date": "2026-11-25",
                    "condition": "多云",
                    "feels_like": 20,
                    "feels_like_min": 17,
                    "feels_like_max": 23,
                    "morning_temp": 17,
                    "evening_temp": 21,
                    "precipitation_probability": 10,
                    "is_rainy": False,
                    "tips": [],
                }
                planner = AsyncMock(
                    side_effect=[
                        {
                            "actions": [
                                {
                                    "name": "lookup_weather",
                                    "args": {
                                        "location": "广州",
                                        "target_date": "2026-11-25",
                                    },
                                },
                                {
                                    "name": "retrieve_style_guidance",
                                    "args": {
                                        "query": "通勤简约",
                                        "preferred_styles": ["简约"],
                                    },
                                },
                            ]
                        },
                        {"actions": []},
                    ]
                )
                with patch(
                    "app.agent.context_graph.LLMService.complete_json",
                    new=planner,
                ), patch(
                    "app.agent.context_graph.get_weather",
                    new=AsyncMock(return_value=weather),
                ), patch(
                    "app.agent.tools.get_weather",
                    new=AsyncMock(return_value=weather),
                ):
                    result = await context_agent.ainvoke(
                        initial,
                        context=AgentContext(session=session, profile_id=1),
                        config={"recursion_limit": 12},
                    )

                self.assertEqual(result["tool_rounds"], 2)
                self.assertTrue(result["rag_sources"])
                self.assertEqual(result["weather"]["feels_like"], 20)
                self.assertEqual(result["route"], "score")

            await engine.dispose()

    async def test_graph_runs_context_score_compose_and_fallback_explanation(self):
        profile = SimpleNamespace(
            id=1,
            explicit_style=None,
            learned_style_weights={},
            height_cm=None,
            weight_kg=None,
            bust_cm=None,
            waist_cm=None,
            hip_cm=None,
            shoe_size=None,
            shoe_size_system="EU",
            measurements_consent=False,
        )
        wardrobe = [
            SimpleNamespace(
                id=1,
                name="白色内搭",
                category="top",
                layer_role="base",
                style_tags=["简约"],
                season_tags=["春", "秋"],
                usage_tags=["日常"],
                color="白色",
                formality=2,
                favorite_score=3,
                rain_safe=False,
                image_path=None,
                metadata_json={},
            ),
            SimpleNamespace(
                id=2,
                name="灰色直筒裤",
                category="bottom",
                layer_role="bottom",
                style_tags=["休闲"],
                season_tags=["春", "秋"],
                usage_tags=["日常"],
                color="灰色",
                formality=2,
                favorite_score=3,
                rain_safe=False,
                image_path=None,
                metadata_json={},
            ),
            SimpleNamespace(
                id=3,
                name="黑色乐福鞋",
                category="shoes",
                layer_role="shoes",
                style_tags=["简约"],
                season_tags=["春", "秋"],
                usage_tags=["日常"],
                color="黑色",
                formality=3,
                favorite_score=3,
                rain_safe=True,
                image_path=None,
                metadata_json={},
            ),
        ]
        weather = {
            "date": "2026-11-25",
            "condition": "多云",
            "feels_like": 22,
            "feels_like_min": 19,
            "feels_like_max": 24,
            "morning_temp": 19,
            "evening_temp": 22,
            "precipitation_probability": 10,
            "is_rainy": False,
            "tips": [],
        }
        request = {
            "profile_id": 1,
            "location": "广州",
            "goal": "日常",
            "style_override": None,
            "target_date": "2026-11-25",
            "exclude_item_ids": [],
            "required_slots": [],
            "top_k": 5,
            "max_outfits": 2,
        }

        with patch(
            "app.agent.context_graph.get_weather",
            new=AsyncMock(return_value=weather),
        ), patch(
            "app.agent.context_graph.LLMService.complete_json",
            new=AsyncMock(side_effect=RuntimeError("test planner disabled")),
        ):
            result = await run_outfit_agent(
                profile=profile,
                wardrobe=wardrobe,
                request=request,
                session=None,
            )

        self.assertTrue(result["outfits"])
        self.assertLessEqual(result["tool_rounds"], 3)
        self.assertEqual(result["trace"]["stage"], "constraints_validated")
        self.assertFalse(result["llm_used"])


if __name__ == "__main__":
    unittest.main()
