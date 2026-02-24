"""Semantic query cache for RAG retrieval results.

Caches RAG search results keyed by query embedding similarity, so that
semantically equivalent queries (e.g. paraphrases) hit the cache instead
of re-running expensive vector search + MaxSim reranking.

Design:
  - Exact-match cache: MD5(query_text) -> results (fast path)
  - Semantic cache: cosine similarity >= threshold -> cache hit (slow path)
  - Backend: Redis (existing app Redis client)
  - TTL: configurable, default 1 hour

Usage::

    cache = SemanticQueryCache(redis_client, embedding_provider)
    results = await cache.get(query)
    if results is None:
        results = await do_retrieval(query)
        await cache.set(query, results)
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

from app.core.logging import logger


@dataclass
class _CacheEntry:
    query: str
    embedding: list[float]
    results: list[dict[str, Any]]
    created_at: float = field(default_factory=time.time)
    ttl: int = 3600


class SemanticQueryCache:
    """Two-level RAG query cache backed by Redis.

    Level 1 (exact): MD5 hash of query text -> instant lookup.
    Level 2 (semantic): cosine similarity scan over recent entries.

    Args:
        redis_client: Async Redis client (``redis.asyncio.Redis``).
        embedding_provider: Provider with ``async embed_dense_text(text) -> list[float]``.
        similarity_threshold: Minimum cosine similarity for a semantic cache hit.
        default_ttl: Cache entry lifetime in seconds.
        max_semantic_scan: Max entries to scan for semantic similarity (perf bound).
        key_prefix: Redis key namespace.
    """

    def __init__(
        self,
        redis_client: Any,
        embedding_provider: Any,
        similarity_threshold: float = 0.95,
        default_ttl: int = 3600,
        max_semantic_scan: int = 200,
        key_prefix: str = "rag_cache",
    ) -> None:
        self._redis = redis_client
        self._embedder = embedding_provider
        self._threshold = similarity_threshold
        self._default_ttl = default_ttl
        self._max_scan = max_semantic_scan
        self._prefix = key_prefix

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    async def get(self, query: str) -> list[dict[str, Any]] | None:
        """Return cached results for ``query``, or ``None`` on miss.

        Checks exact match first, then semantic similarity.
        """
        # Level 1: exact match
        exact_key = self._exact_key(query)
        raw = await self._redis.get(exact_key)
        if raw:
            try:
                entry = _CacheEntry(**json.loads(raw))
                if not self._is_expired(entry):
                    logger.debug(f"query_cache: exact hit for '{query[:60]}'")
                    return entry.results
            except Exception as exc:
                logger.debug(f"query_cache: corrupt exact entry: {exc}")

        # Level 2: semantic similarity
        try:
            query_vec = np.asarray(
                await self._embedder.embed_dense_text(query), dtype=np.float32
            )
            result = await self._semantic_lookup(query_vec)
            if result is not None:
                logger.debug(f"query_cache: semantic hit for '{query[:60]}'")
                return result
        except Exception as exc:
            logger.debug(f"query_cache: semantic lookup failed: {exc}")

        return None

    async def set(
        self,
        query: str,
        results: list[dict[str, Any]],
        ttl: int | None = None,
    ) -> None:
        """Store ``results`` for ``query`` in the cache."""
        effective_ttl = ttl if ttl is not None else self._default_ttl
        try:
            embedding = await self._embedder.embed_dense_text(query)
        except Exception as exc:
            logger.debug(f"query_cache: embedding failed, skipping cache write: {exc}")
            return

        entry = _CacheEntry(
            query=query,
            embedding=list(embedding),
            results=results,
            ttl=effective_ttl,
        )
        payload = json.dumps(asdict(entry), default=str)

        # Exact key
        exact_key = self._exact_key(query)
        await self._redis.setex(exact_key, effective_ttl, payload)

        # Register in semantic index (sorted set by timestamp for FIFO eviction)
        index_key = f"{self._prefix}:index"
        await self._redis.zadd(index_key, {exact_key: time.time()})
        # Trim index to max_semantic_scan entries
        await self._redis.zremrangebyrank(index_key, 0, -(self._max_scan + 2))

        logger.debug(f"query_cache: stored '{query[:60]}' (ttl={effective_ttl}s)")

    async def invalidate(self, query: str) -> None:
        """Remove a specific query from the cache."""
        exact_key = self._exact_key(query)
        await self._redis.delete(exact_key)
        await self._redis.zrem(f"{self._prefix}:index", exact_key)

    async def clear(self) -> int:
        """Remove all cache entries. Returns number of keys deleted."""
        index_key = f"{self._prefix}:index"
        keys = await self._redis.zrange(index_key, 0, -1)
        if keys:
            await self._redis.delete(*keys)
        await self._redis.delete(index_key)
        return len(keys)

    # ------------------------------------------------------------------ #
    # Internals                                                            #
    # ------------------------------------------------------------------ #

    def _exact_key(self, query: str) -> str:
        digest = hashlib.md5(query.encode("utf-8")).hexdigest()
        return f"{self._prefix}:{digest}"

    @staticmethod
    def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

    @staticmethod
    def _is_expired(entry: _CacheEntry) -> bool:
        return (time.time() - entry.created_at) > entry.ttl

    async def _semantic_lookup(
        self, query_vec: np.ndarray
    ) -> list[dict[str, Any]] | None:
        """Scan recent cache entries for a semantically similar query."""
        index_key = f"{self._prefix}:index"
        # Most recent entries first
        keys = await self._redis.zrevrange(index_key, 0, self._max_scan - 1)
        if not keys:
            return None

        for key in keys:
            raw = await self._redis.get(key)
            if not raw:
                continue
            try:
                entry = _CacheEntry(**json.loads(raw))
            except Exception:
                continue
            if self._is_expired(entry):
                continue
            cached_vec = np.asarray(entry.embedding, dtype=np.float32)
            sim = self._cosine_similarity(query_vec, cached_vec)
            if sim >= self._threshold:
                return entry.results

        return None
