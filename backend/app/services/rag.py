from __future__ import annotations

import math
import re
import hashlib
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KnowledgeChunk


TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")


def _tokens(text: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(text) if len(token) > 1}


def _bm25_score(query_tokens: set[str], doc_tokens: set[str]) -> float:
    score = 0.0
    for token in query_tokens:
        if token in doc_tokens:
            score += 1.0
    return score


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_a = math.sqrt(sum(a * a for a in left))
    norm_b = math.sqrt(sum(b * b for b in right))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


def _hash_vector(text: str, dim: int = 256) -> list[float]:
    """轻量本地向量：把 token 哈希到固定维度，用于无外部模型时的向量检索。"""
    vector = [0.0] * dim
    for token in _tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).hexdigest()[:8]
        vector[int(digest, 16) % dim] += 1.0
    norm = math.sqrt(sum(value * value for value in vector))
    if not norm:
        return vector
    return [value / norm for value in vector]


class RagService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def retrieve(
        self,
        query: str,
        preferred_styles: set[str],
        top_k: int = 4,
    ) -> list[KnowledgeChunk]:
        result = await self.session.execute(select(KnowledgeChunk))
        chunks = list(result.scalars())
        query_tokens = _tokens(query) | {style.lower() for style in preferred_styles}
        query_vector = _hash_vector(query)
        ranked: list[tuple[float, KnowledgeChunk]] = []
        for chunk in chunks:
            keyword_score = _bm25_score(query_tokens, _tokens(chunk.content))
            vector_score = 0.0
            if chunk.embedding:
                vector_score = _cosine(query_vector, chunk.embedding) * 2.0
            tag_bonus = 1.0 if query_tokens & {tag.lower() for tag in chunk.tags} else 0.0
            ranked.append((keyword_score + vector_score + tag_bonus, chunk))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in ranked[:top_k]]


async def seed_knowledge(session: AsyncSession) -> int:
    path = Path(__file__).parents[3] / "data" / "style_knowledge.md"
    if not path.exists():
        return 0
    existing = await session.execute(select(KnowledgeChunk.id))
    if existing.scalars().first():
        return 0
    text = path.read_text(encoding="utf-8")
    sections = text.split("\n## ")
    inserted = 0
    for section in sections:
        if not section.strip():
            continue
        title = section.split("\n", 1)[0].strip()
        content = section
        tags = [token for token in _tokens(title) if token]
        session.add(
            KnowledgeChunk(
                title=title[:160],
                content=content,
                source=str(path),
                tags=tags,
                embedding=_hash_vector(content),
            )
        )
        inserted += 1
    await session.commit()
    return inserted
