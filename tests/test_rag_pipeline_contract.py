from __future__ import annotations

from typing import Any

import pytest

from app.core.rag import rag_pipeline as rp


class MemoryRedis:
    def __init__(self) -> None:
        self.kv: dict[str, Any] = {}
        self.sorted_sets: dict[str, dict[str, float]] = {}

    async def get(self, key: str) -> Any:
        return self.kv.get(key)

    async def setex(self, key: str, ttl: int, value: str) -> None:
        _ = ttl
        self.kv[key] = value

    async def zadd(self, key: str, mapping: dict[str, float]) -> None:
        bucket = self.sorted_sets.setdefault(key, {})
        bucket.update(mapping)

    async def zrevrange(self, key: str, start: int, stop: int) -> list[str]:
        bucket = self.sorted_sets.get(key, {})
        ordered = sorted(bucket.items(), key=lambda item: item[1], reverse=True)
        members = [member for member, _ in ordered]
        if stop < 0:
            stop = len(members) + stop
        if stop < start:
            return []
        return members[start : stop + 1]

    async def zrange(self, key: str, start: int, stop: int) -> list[str]:
        bucket = self.sorted_sets.get(key, {})
        ordered = sorted(bucket.items(), key=lambda item: item[1])
        members = [member for member, _ in ordered]
        if stop < 0:
            stop = len(members) + stop
        if stop < start:
            return []
        return members[start : stop + 1]

    async def zremrangebyrank(self, key: str, start: int, stop: int) -> None:
        members = await self.zrange(key, start, stop)
        bucket = self.sorted_sets.get(key, {})
        for member in members:
            bucket.pop(member, None)

    async def zrem(self, key: str, member: str) -> None:
        self.sorted_sets.get(key, {}).pop(member, None)

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self.kv.pop(key, None)
            self.sorted_sets.pop(key, None)


class Embedder:
    async def embed_dense_text(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        return [[1.0, 0.0, 0.0]]


class ReversePipeline:
    async def rerank(self, query: str, candidates: list[Any], top_k: int) -> list[Any]:
        _ = query
        return list(reversed(candidates))[:top_k]


@pytest.mark.asyncio
async def test_maybe_rerank_disabled_returns_top_k_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rp.settings, "rag_rerank_enabled", False, raising=False)
    hits = [
        {"score": 1.0, "file_id": "f1", "page_number": 1, "text_preview": "a"},
        {"score": 0.8, "file_id": "f2", "page_number": 2, "text_preview": "b"},
        {"score": 0.7, "file_id": "f3", "page_number": 3, "text_preview": "c"},
    ]

    result = await rp.maybe_rerank("q", hits, top_k=2)
    assert result == hits[:2]


@pytest.mark.asyncio
async def test_maybe_rerank_enabled_uses_pipeline_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rp.settings, "rag_rerank_enabled", True, raising=False)
    monkeypatch.setattr(rp, "_build_reranker", lambda: ReversePipeline())
    hits = [
        {"score": 0.1, "file_id": "f1", "page_number": 1, "text_preview": "a"},
        {"score": 0.2, "file_id": "f2", "page_number": 2, "text_preview": "b"},
    ]

    result = await rp.maybe_rerank("q", hits, top_k=2)
    assert [item["file_id"] for item in result] == ["f2", "f1"]


@pytest.mark.asyncio
async def test_cache_scope_isolated_in_rag_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rp.settings, "rag_cache_enabled", True, raising=False)
    monkeypatch.setattr(rp.settings, "rag_cache_similarity", 0.95, raising=False)
    monkeypatch.setattr(rp.settings, "rag_cache_ttl", 3600, raising=False)
    redis = MemoryRedis()
    embedder = Embedder()
    value = [{"file_id": "f9", "score": 0.99}]

    await rp.maybe_cache_set(
        "shared query",
        value,
        redis,
        embedder,
        cache_scope="base-a",
    )

    hit_a = await rp.maybe_cache_get(
        "shared query",
        redis,
        embedder,
        cache_scope="base-a",
    )
    hit_b = await rp.maybe_cache_get(
        "shared query",
        redis,
        embedder,
        cache_scope="base-b",
    )

    assert hit_a == value
    assert hit_b is None
