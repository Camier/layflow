from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.rag.query_cache import SemanticQueryCache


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
        bucket = self.sorted_sets.get(key, {})
        bucket.pop(member, None)

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self.kv.pop(key, None)
            self.sorted_sets.pop(key, None)


class TrackingEmbedder:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[list[str]] = []

    async def embed_dense_text(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        query = texts[0]
        return [self.vectors[query]]


@pytest.mark.asyncio
async def test_semantic_cache_hit_when_similarity_equals_threshold() -> None:
    redis = MemoryRedis()
    embedder = TrackingEmbedder(
        {
            "alpha": [1.0, 0.0],
            "alpha paraphrase": [1.0, 0.0],
        }
    )
    cache = SemanticQueryCache(
        redis_client=redis,
        embedding_provider=embedder,
        similarity_threshold=1.0,
        key_prefix="rag_cache_test",
    )
    expected = [{"file_id": "f1", "score": 0.9}]

    await cache.set_scoped("alpha", expected, scope="base-a")
    hit = await cache.get_scoped("alpha paraphrase", scope="base-a")

    assert hit == expected
    assert all(isinstance(call, list) and len(call) == 1 for call in embedder.calls)


@pytest.mark.asyncio
async def test_semantic_cache_miss_when_similarity_below_threshold() -> None:
    redis = MemoryRedis()
    embedder = TrackingEmbedder(
        {
            "q1": [1.0, 0.0],
            "q2": [0.0, 1.0],
        }
    )
    cache = SemanticQueryCache(
        redis_client=redis,
        embedding_provider=embedder,
        similarity_threshold=0.8,
        key_prefix="rag_cache_test",
    )
    await cache.set_scoped("q1", [{"id": "a"}], scope="base-a")

    hit = await cache.get_scoped("q2", scope="base-a")
    assert hit is None


@pytest.mark.asyncio
async def test_semantic_cache_scope_isolation() -> None:
    redis = MemoryRedis()
    embedder = TrackingEmbedder({"shared query": [0.5, 0.5]})
    cache = SemanticQueryCache(
        redis_client=redis,
        embedding_provider=embedder,
        similarity_threshold=0.9,
        key_prefix="rag_cache_test",
    )
    expected = [{"file_id": "scoped", "score": 1.0}]

    await cache.set_scoped("shared query", expected, scope="base-a")

    assert await cache.get_scoped("shared query", scope="base-a") == expected
    assert await cache.get_scoped("shared query", scope="base-b") is None


@pytest.mark.asyncio
async def test_semantic_cache_expired_entry_not_returned() -> None:
    redis = MemoryRedis()
    embedder = TrackingEmbedder({"alpha": [1.0, 0.0]})
    cache = SemanticQueryCache(
        redis_client=redis,
        embedding_provider=embedder,
        similarity_threshold=0.9,
        key_prefix="rag_cache_test",
    )
    await cache.set_scoped("alpha", [{"file_id": "old"}], scope="base-a", ttl=1)

    # Force age beyond TTL in stored entry.
    keys = list(redis.kv.keys())
    assert keys
    payload = json.loads(redis.kv[keys[0]])
    payload["created_at"] = 0
    redis.kv[keys[0]] = json.dumps(payload)

    hit = await cache.get_scoped("alpha", scope="base-a")
    assert hit is None


@pytest.mark.asyncio
async def test_semantic_cache_prefers_highest_similarity() -> None:
    redis = MemoryRedis()
    embedder = TrackingEmbedder(
        {
            "older-best": [1.0, 0.0],
            "recent-weaker": [0.96, 0.28],
            "probe": [1.0, 0.0],
        }
    )
    cache = SemanticQueryCache(
        redis_client=redis,
        embedding_provider=embedder,
        similarity_threshold=0.95,
        key_prefix="rag_cache_test",
    )

    await cache.set_scoped("older-best", [{"id": "best"}], scope="base-a")
    await cache.set_scoped("recent-weaker", [{"id": "weaker"}], scope="base-a")

    hit = await cache.get_scoped("probe", scope="base-a")
    assert hit == [{"id": "best"}]


@pytest.mark.asyncio
async def test_semantic_lookup_skips_bad_dimension_entry() -> None:
    redis = MemoryRedis()
    embedder = TrackingEmbedder(
        {
            "good": [1.0, 0.0],
            "probe": [1.0, 0.0],
        }
    )
    cache = SemanticQueryCache(
        redis_client=redis,
        embedding_provider=embedder,
        similarity_threshold=0.9,
        key_prefix="rag_cache_test",
    )

    await cache.set_scoped("good", [{"id": "good"}], scope="base-a")

    # Inject malformed semantic entry with incompatible embedding dimension.
    bad_key = "rag_cache_test:bad"
    bad_payload = json.dumps(
        {
            "query": "bad",
            "embedding": [0.1, 0.2, 0.3],
            "results": [{"id": "bad"}],
            "created_at": 9999999999.0,
            "ttl": 3600,
        }
    )
    redis.kv[bad_key] = bad_payload
    index_key = cache._index_key(scope="base-a")
    redis.sorted_sets.setdefault(index_key, {})
    redis.sorted_sets[index_key][bad_key] = 9999999999.0

    hit = await cache.get_scoped("probe", scope="base-a")
    assert hit == [{"id": "good"}]
