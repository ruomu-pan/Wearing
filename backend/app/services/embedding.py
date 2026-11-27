from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
from functools import lru_cache
from typing import Any

import httpx

from app.core.config import get_settings


logger = logging.getLogger(__name__)
TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")
_LOCAL_MODELS: dict[str, Any] = {}


class EmbeddingError(RuntimeError):
    pass


def _tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for value in TOKEN_RE.findall(text.lower()):
        tokens.append(value)
        if any("\u4e00" <= char <= "\u9fff" for char in value):
            tokens.extend(value[index : index + 2] for index in range(len(value) - 1))
            tokens.extend(value[index : index + 3] for index in range(len(value) - 2))
    return tokens


def hash_embedding(text: str, dimensions: int = 512) -> list[float]:
    """Deterministic offline embedding used only by tests and explicit fallback."""
    vector = [0.0] * dimensions
    for token in _tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).hexdigest()
        index = int(digest[:8], 16) % dimensions
        sign = -1.0 if int(digest[8:10], 16) % 2 else 1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if not norm:
        return vector
    return [value / norm for value in vector]


class EmbeddingService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.provider = self.settings.embedding_provider.strip().lower()
        self.model_name = self.settings.embedding_model
        self.dimensions = self.settings.embedding_dimensions

    @property
    def version(self) -> str:
        return self.settings.effective_embedding_version

    def _validate_vector(self, vector: list[float]) -> list[float]:
        if len(vector) != self.dimensions:
            raise EmbeddingError(
                f"Embedding 维度不匹配：期望 {self.dimensions}，实际 {len(vector)}"
            )
        return [float(value) for value in vector]

    async def embed_many(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.provider in {"hash", "local_fallback"}:
            return [
                self._validate_vector(hash_embedding(text, self.dimensions))
                for text in texts
            ]
        if self.provider in {
            "sentence_transformers",
            "sentence-transformers",
            "local",
        }:
            return await self._embed_local(texts)
        if self.provider in {"openai", "openai_compatible", "api"}:
            return await self._embed_api(texts)
        raise EmbeddingError(f"不支持的 Embedding Provider: {self.provider}")

    async def embed_one(self, text: str) -> list[float]:
        vectors = await self.embed_many([text])
        return vectors[0]

    async def _embed_local(self, texts: list[str]) -> list[list[float]]:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingError(
                "未安装 sentence-transformers，请安装依赖或切换 EMBEDDING_PROVIDER"
            ) from exc

        try:
            model = _LOCAL_MODELS.get(self.model_name)
            if model is None:
                model = await asyncio.to_thread(
                    SentenceTransformer,
                    self.model_name,
                )
                _LOCAL_MODELS[self.model_name] = model
            vectors = await asyncio.to_thread(
                model.encode,
                texts,
                normalize_embeddings=True,
                batch_size=self.settings.embedding_batch_size,
            )
        except Exception as exc:
            raise EmbeddingError(f"本地 Embedding 生成失败: {exc}") from exc

        return [self._validate_vector(vector.tolist()) for vector in vectors]

    async def _embed_api(self, texts: list[str]) -> list[list[float]]:
        api_key = self.settings.effective_embedding_api_key
        if not api_key:
            raise EmbeddingError("Embedding API Key 未配置")

        base = self.settings.effective_embedding_api_base.rstrip("/")
        if not base.endswith("/v1"):
            base = f"{base}/v1"

        async with httpx.AsyncClient(
            timeout=self.settings.llm_timeout_seconds
        ) as client:
            response = await client.post(
                f"{base}/embeddings",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model_name,
                    "input": texts,
                    "dimensions": self.dimensions,
                },
            )
            response.raise_for_status()

        payload = response.json()
        rows = sorted(payload.get("data") or [], key=lambda row: row["index"])
        if len(rows) != len(texts):
            raise EmbeddingError(
                f"Embedding API 返回 {len(rows)} 条结果，期望 {len(texts)} 条"
            )
        return [
            self._validate_vector([float(value) for value in row["embedding"]])
            for row in rows
        ]


@lru_cache
def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()
