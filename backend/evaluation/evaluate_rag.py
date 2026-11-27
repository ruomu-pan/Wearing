from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.base import SessionLocal
from app.db.models import KnowledgeChunk
from app.services.llm import LLMService
from app.services.rag import RagService, seed_knowledge

from evaluation.rag_metrics import (
    citation_metrics,
    mean_metric,
    recall_at_k,
    reciprocal_rank,
)


ROOT = Path(__file__).parent
CASES_PATH = ROOT / "rag_cases.json"
REPORT_DIR = Path(
    os.environ.get("RAG_REPORT_DIR", str(ROOT / "reports"))
)


def _extract_citation_ids(payload: dict[str, Any]) -> list[int]:
    result: set[int] = set()
    for citation in payload.get("citations", []):
        try:
            result.add(int(citation.get("chunk_id")))
        except (TypeError, ValueError, AttributeError):
            continue
    return sorted(result)


async def _generation_answer(
    case: dict[str, Any],
    chunks: list[Any],
) -> dict[str, Any]:
    knowledge = [
        {
            "chunk_id": chunk.id,
            "title": chunk.title,
            "content": chunk.content,
        }
        for chunk in chunks
    ]
    system = (
        "你是 RAG 评测助手。仅依据提供的知识片段回答。"
        "没有依据时 citations 必须为空，不要编造。"
        "输出 JSON：{\"answer\":\"...\",\"citations\":"
        "[{\"chunk_id\":1,\"claim\":\"...\"}]}。"
    )
    user = json.dumps(
        {"query": case["query"], "knowledge": knowledge},
        ensure_ascii=False,
    )
    return await LLMService().complete_json(system, user)


async def evaluate(with_generation: bool) -> dict[str, Any]:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    async with SessionLocal() as session:
        await seed_knowledge(session)
        all_chunks = list(
            (await session.execute(select(KnowledgeChunk))).scalars()
        )
        title_to_id = {chunk.title: chunk.id for chunk in all_chunks}
        service = RagService(session)

        results: list[dict[str, Any]] = []
        citation_answers: list[dict[str, Any]] = []
        generation_errors: list[str] = []

        for case in cases:
            chunks, trace = await service.retrieve_with_trace(
                query=case["query"],
                preferred_styles=set(case.get("preferred_styles", [])),
                top_k=8,
            )
            retrieved_ids = [chunk.id for chunk in chunks]
            relevant_ids = {
                title_to_id[title]
                for title in case.get("relevant_titles", [])
                if title in title_to_id
            }
            result = {
                "id": case["id"],
                "query": case["query"],
                "retrieved_ids": retrieved_ids,
                "retrieved_titles": [chunk.title for chunk in chunks],
                "relevant_ids": sorted(relevant_ids),
                "recall_at_4": recall_at_k(retrieved_ids, relevant_ids, 4),
                "recall_at_8": recall_at_k(retrieved_ids, relevant_ids, 8),
                "reciprocal_rank": reciprocal_rank(retrieved_ids, relevant_ids),
                "trace": trace,
            }

            if with_generation:
                try:
                    answer = await _generation_answer(case, chunks)
                    cited_ids = _extract_citation_ids(answer)
                    valid_ids = relevant_ids or (set(retrieved_ids) if not case["must_cite"] else set())
                    citation_answers.append(
                        {
                            "id": case["id"],
                            "required": bool(case["must_cite"]),
                            "retrieved_ids": retrieved_ids,
                            "valid_ids": sorted(valid_ids),
                            "cited_ids": cited_ids,
                        }
                    )
                    result["citations"] = cited_ids
                except Exception as exc:
                    generation_errors.append(f"{case['id']}: {exc}")
            results.append(result)

    labeled_results = [result for result in results if result["relevant_ids"]]
    metrics: dict[str, Any] = {
        "case_count": len(results),
        "labeled_case_count": len(labeled_results),
        "recall_at_4": mean_metric(
            result["recall_at_4"] for result in labeled_results
        ),
        "recall_at_8": mean_metric(
            result["recall_at_8"] for result in labeled_results
        ),
        "mrr_at_8": mean_metric(
            result["reciprocal_rank"] for result in labeled_results
        ),
        "hit_rate_at_4": mean_metric(
            1.0 if result["recall_at_4"] > 0 else 0.0
            for result in labeled_results
        ),
        "vector_backend_counts": {},
        "generation_errors": generation_errors,
        "citation_coverage": None,
        "citation_precision": None,
        "hallucinated_citation_rate": None,
    }
    for result in results:
        backend = result["trace"].get("vector_backend", "unknown")
        metrics["vector_backend_counts"][backend] = (
            metrics["vector_backend_counts"].get(backend, 0) + 1
        )

    if with_generation and citation_answers:
        metrics.update(citation_metrics(citation_answers))

    report = {"metrics": metrics, "results": results}
    REPORT_DIR.mkdir(exist_ok=True)
    (REPORT_DIR / "rag_latest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--with-generation", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(evaluate(args.with_generation))
    metrics = report["metrics"]
    print(json.dumps(metrics, ensure_ascii=False, indent=2))

    if args.strict:
        failed = (
            metrics["recall_at_4"] < 0.80
            or metrics["mrr_at_8"] < 0.70
            or metrics["vector_backend_counts"].get("disabled", 0) > 0
        )
        if args.with_generation:
            failed = failed or (
                metrics["citation_coverage"] is None
                or metrics["citation_coverage"] < 0.85
                or metrics["citation_precision"] is None
                or metrics["citation_precision"] < 0.95
                or metrics["hallucinated_citation_rate"] > 0
            )
        if failed:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
