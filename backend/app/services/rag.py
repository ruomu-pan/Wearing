from __future__ import annotations

import hashlib
import logging
import math
import re
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import KnowledgeChunk
from app.services.embedding import EmbeddingError, get_embedding_service


logger = logging.getLogger(__name__)
TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")


def _tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for value in TOKEN_RE.findall(text.lower()):
        if len(value) > 1:
            tokens.add(value)
        if any("\u4e00" <= char <= "\u9fff" for char in value):
            tokens.update(
                value[index : index + 2] for index in range(len(value) - 1)
            )
            tokens.update(
                value[index : index + 3] for index in range(len(value) - 2)
            )
    return tokens


def _lexical_score(query_tokens: set[str], document: str) -> float:
    document_tokens = _tokens(document)
    if not query_tokens or not document_tokens:
        return 0.0
    overlap = query_tokens & document_tokens
    return len(overlap) / math.sqrt(len(query_tokens) * len(document_tokens))


def _cosine(left: list[float] | None, right: list[float] | None) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_a = math.sqrt(sum(value * value for value in left))
    norm_b = math.sqrt(sum(value * value for value in right))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


def reciprocal_rank_fusion(
    vector_ids: list[int],
    lexical_ids: list[int],
    k: int = 60,
) -> list[int]:
    scores: dict[int, float] = {}
    for rank, item_id in enumerate(vector_ids, start=1):
        scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    for rank, item_id in enumerate(lexical_ids, start=1):
        scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return [
        item_id
        for item_id, _ in sorted(
            scores.items(),
            key=lambda value: value[1],
            reverse=True,
        )
    ]


class RagService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.settings = get_settings()
        self.embedding_service = get_embedding_service()

    async def _all_chunks(self) -> list[KnowledgeChunk]:
        result = await self.session.execute(
            select(KnowledgeChunk).order_by(KnowledgeChunk.id)
        )
        return list(result.scalars())

    async def _lexical_candidates(
        self,
        query_tokens: set[str],
        *,
        limit: int = 128,
    ) -> list[KnowledgeChunk]:
        """Bounds lexical candidates in SQL before Python scoring.

        Longest terms are preferred because they carry more specific intent
        than CJK bi-grams. If no token matches, a bounded chronological sample
        is used as a safe fallback.
        """

        terms = sorted(
            (
                token
                for token in query_tokens
                if len(token) >= 2 and "%" not in token and "_" not in token
            ),
            key=lambda value: (-len(value), value),
        )[:16]
        if not terms:
            return list(
                (
                    await self.session.execute(
                        select(KnowledgeChunk)
                        .order_by(KnowledgeChunk.id)
                        .limit(limit)
                    )
                ).scalars()
            )
        conditions = []
        for term in terms:
            pattern = f"%{term}%"
            conditions.append(KnowledgeChunk.title.ilike(pattern))
            conditions.append(KnowledgeChunk.content.ilike(pattern))
        rows = list(
            (
                await self.session.execute(
                    select(KnowledgeChunk)
                    .where(or_(*conditions))
                    .order_by(KnowledgeChunk.id)
                    .limit(limit)
                )
            ).scalars()
        )
        if rows:
            return rows
        return list(
            (
                await self.session.execute(
                    select(KnowledgeChunk)
                    .order_by(KnowledgeChunk.id)
                    .limit(limit)
                )
            ).scalars()
        )

    async def _vector_ranking(
        self,
        query_vector: list[float],
        limit: int,
    ) -> tuple[list[KnowledgeChunk], list[float], str]:
        bind = self.session.get_bind()
        dialect = bind.dialect.name if bind is not None else ""
        version = self.embedding_service.version

        if dialect == "postgresql":
            distance = KnowledgeChunk.embedding_v2.cosine_distance(
                query_vector
            ).label("distance")
            stmt = (
                select(KnowledgeChunk, distance)
                .where(
                    KnowledgeChunk.embedding_v2.is_not(None),
                    KnowledgeChunk.embedding_version == version,
                )
                .order_by(distance)
                .limit(limit)
            )
            rows = (await self.session.execute(stmt)).all()
            return (
                [row[0] for row in rows],
                [float(row[1]) for row in rows],
                "pgvector",
            )

        chunks = [
            chunk
            for chunk in await self._all_chunks()
            if chunk.embedding_v2 and chunk.embedding_version == version
        ]
        ranked = sorted(
            (
                (_cosine(query_vector, chunk.embedding_v2), chunk)
                for chunk in chunks
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )[:limit]
        return (
            [chunk for _, chunk in ranked],
            [1.0 - score for score, _ in ranked],
            "application_cosine",
        )

    async def retrieve_with_trace(
        self,
        query: str,
        preferred_styles: set[str],
        top_k: int = 4,
    ) -> tuple[list[KnowledgeChunk], dict[str, Any]]:
        query_tokens = _tokens(query) | {
            style.lower() for style in preferred_styles
        }
        lexical_chunks = await self._lexical_candidates(
            query_tokens
        )

        lexical_ranked = sorted(
            (
                (
                    _lexical_score(
                        query_tokens,
                        f"{chunk.title} {chunk.content} {' '.join(chunk.tags or [])}",
                    ),
                    chunk,
                )
                for chunk in lexical_chunks
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        lexical_ranked = [pair for pair in lexical_ranked if pair[0] > 0][:12]

        vector_chunks: list[KnowledgeChunk] = []
        vector_distances: list[float] = []
        vector_backend = "disabled"
        embedding_error: str | None = None
        query_vector: list[float] | None = None

        try:
            query_vector = await self.embedding_service.embed_one(query)
            vector_chunks, vector_distances, vector_backend = (
                await self._vector_ranking(query_vector, limit=12)
            )
        except EmbeddingError as exc:
            embedding_error = str(exc)
            logger.warning("query embedding unavailable: %s", exc)
        except Exception as exc:
            embedding_error = f"vector retrieval failed: {exc}"
            logger.exception("vector retrieval failed")

        chunk_by_id = {
            chunk.id: chunk
            for chunk in [*lexical_chunks, *vector_chunks]
        }
        vector_ids = [chunk.id for chunk in vector_chunks]
        lexical_ids = [chunk.id for _, chunk in lexical_ranked]
        fused_ids = reciprocal_rank_fusion(vector_ids, lexical_ids)

        if not fused_ids:
            fused_ids = lexical_ids[:top_k]

        selected = [
            chunk_by_id[chunk_id]
            for chunk_id in fused_ids[:top_k]
            if chunk_id in chunk_by_id
        ]

        lexical_scores = {
            chunk.id: score for score, chunk in lexical_ranked
        }
        vector_distance_by_id = {
            chunk.id: distance
            for chunk, distance in zip(vector_chunks, vector_distances)
        }
        trace = {
            "query": query,
            "embedding_provider": self.embedding_service.provider,
            "embedding_model": self.embedding_service.model_name,
            "embedding_version": self.embedding_service.version,
            "vector_backend": vector_backend,
            "embedding_error": embedding_error,
            "vector_top_k": vector_ids,
            "lexical_top_k": lexical_ids,
            "fused_top_k": fused_ids[:top_k],
            "returned_ids": [chunk.id for chunk in selected],
            "ranking": [
                {
                    "chunk_id": chunk.id,
                    "title": chunk.title,
                    "lexical_score": round(lexical_scores.get(chunk.id, 0.0), 6),
                    "vector_distance": (
                        round(vector_distance_by_id[chunk.id], 6)
                        if chunk.id in vector_distance_by_id
                        else None
                    ),
                    "rank": rank,
                }
                for rank, chunk in enumerate(selected, start=1)
            ],
        }
        return selected, trace

    async def retrieve(
        self,
        query: str,
        preferred_styles: set[str],
        top_k: int = 4,
    ) -> list[KnowledgeChunk]:
        chunks, _ = await self.retrieve_with_trace(
            query=query,
            preferred_styles=preferred_styles,
            top_k=top_k,
        )
        return chunks


def _content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _knowledge_sections() -> list[dict[str, Any]]:
    path = Path(__file__).parents[3] / "data" / "style_knowledge.md"
    if not path.exists():
        return []

    text = path.read_text(encoding="utf-8")
    sections = re.split(r"\n(?=#{1,2}\s+)", text)
    result: list[dict[str, Any]] = []
    for section in sections:
        if not section.strip():
            continue
        title = section.split("\n", 1)[0].lstrip("# ").strip()
        content = section.strip()
        result.append(
            {
                "title": title[:160],
                "content": content,
                "source": str(path),
                "tags": sorted(_tokens(title)),
                "content_hash": _content_hash(content),
            }
        )
    return result


async def seed_knowledge(session: AsyncSession) -> int:
    sections = _knowledge_sections()
    if not sections:
        return 0

    source_path = sections[0]["source"]
    desired_contents = {section["content"] for section in sections}
    existing_result = await session.execute(select(KnowledgeChunk))
    existing = list(existing_result.scalars())
    for chunk in existing:
        if chunk.source == source_path and chunk.content not in desired_contents:
            await session.delete(chunk)
    existing = [
        chunk
        for chunk in existing
        if chunk.source != source_path or chunk.content in desired_contents
    ]
    by_hash = {
        chunk.content_hash: chunk
        for chunk in existing
        if chunk.content_hash
    }
    by_content = {chunk.content: chunk for chunk in existing}

    inserted_chunks: list[KnowledgeChunk] = []
    for section in sections:
        if (
            section["content_hash"] in by_hash
            or section["content"] in by_content
        ):
            continue
        chunk = KnowledgeChunk(
            title=section["title"],
            content=section["content"],
            source=section["source"],
            tags=section["tags"],
            content_hash=section["content_hash"],
        )
        session.add(chunk)
        inserted_chunks.append(chunk)

    await session.flush()
    all_chunks = list((await session.execute(select(KnowledgeChunk))).scalars())
    embedding_service = get_embedding_service()
    version = embedding_service.version
    stale = [
        chunk
        for chunk in all_chunks
        if not chunk.embedding_v2 or chunk.embedding_version != version
    ]

    reindexed_count = 0
    if stale:
        try:
            vectors = await embedding_service.embed_many(
                [chunk.content for chunk in stale]
            )
            for chunk, vector in zip(stale, vectors):
                chunk.embedding_v2 = vector
                chunk.embedding_model = embedding_service.model_name
                chunk.embedding_version = version
                reindexed_count += 1
                if not chunk.content_hash:
                    chunk.content_hash = _content_hash(chunk.content)
        except EmbeddingError as exc:
            logger.warning("knowledge embeddings unavailable: %s", exc)
        except Exception:
            logger.exception("knowledge embedding generation failed")

    await session.commit()
    return len(inserted_chunks) + reindexed_count
