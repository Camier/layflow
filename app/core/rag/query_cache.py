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
        exact_key = self._exact_key(query, scope="")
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
            query_vec = await self._embed_query(query)
            result = await self._semantic_lookup(query_vec, scope="")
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
            embedding = await self._embed_query(query)
        except Exception as exc:
            logger.debug(f"query_cache: embedding failed, skipping cache write: {exc}")
            return

        entry = _CacheEntry(
            query=query,
            embedding=embedding.tolist(),
            results=results,
            ttl=effective_ttl,
        )
        payload = json.dumps(asdict(entry), default=str)

        # Exact key
        exact_key = self._exact_key(query, scope="")
        await self._redis.setex(exact_key, effective_ttl, payload)

        # Register in semantic index (sorted set by timestamp for FIFO eviction)
        index_key = self._index_key(scope="")
        await self._redis.zadd(index_key, {exact_key: time.time()})
        # Trim index to max_semantic_scan entries
        await self._redis.zremrangebyrank(index_key, 0, -(self._max_scan + 2))

        logger.debug(f"query_cache: stored '{query[:60]}' (ttl={effective_ttl}s)")

    async def invalidate(self, query: str, *, scope: str = "") -> None:
        """Remove a specific query from the cache."""
        exact_key = self._exact_key(query, scope=scope)
        await self._redis.delete(exact_key)
        await self._redis.zrem(self._index_key(scope=scope), exact_key)

    async def clear(self, *, scope: str = "") -> int:
        """Remove all cache entries. Returns number of keys deleted."""
        index_key = self._index_key(scope=scope)
        keys = await self._redis.zrange(index_key, 0, -1)
        if keys:
            await self._redis.delete(*keys)
        await self._redis.delete(index_key)
        return len(keys)

    async def get_scoped(self, query: str, *, scope: str) -> list[dict[str, Any]] | None:
        """Scoped cache lookup for retrieval context isolation."""
        exact_key = self._exact_key(query, scope=scope)
        raw = await self._redis.get(exact_key)
        if raw:
            try:
                entry = _CacheEntry(**json.loads(raw))
                if not self._is_expired(entry):
                    logger.debug(
                        "query_cache: exact hit for '%s' in scope=%s",
                        query[:60],
                        self._scope_tag(scope),
                    )
                    return entry.results
            except Exception as exc:
                logger.debug(f"query_cache: corrupt exact entry: {exc}")

        try:
            query_vec = await self._embed_query(query)
            result = await self._semantic_lookup(query_vec, scope=scope)
            if result is not None:
                logger.debug(
                    "query_cache: semantic hit for '%s' in scope=%s",
                    query[:60],
                    self._scope_tag(scope),
                )
                return result
        except Exception as exc:
            logger.debug(f"query_cache: semantic lookup failed: {exc}")

        return None

    async def set_scoped(
        self,
        query: str,
        results: list[dict[str, Any]],
        *,
        scope: str,
        ttl: int | None = None,
    ) -> None:
        """Scoped cache write for retrieval context isolation."""
        effective_ttl = ttl if ttl is not None else self._default_ttl
        try:
            embedding = await self._embed_query(query)
        except Exception as exc:
            logger.debug(f"query_cache: embedding failed, skipping cache write: {exc}")
            return

        entry = _CacheEntry(
            query=query,
            embedding=embedding.tolist(),
            results=results,
            ttl=effective_ttl,
        )
        payload = json.dumps(asdict(entry), default=str)

        exact_key = self._exact_key(query, scope=scope)
        await self._redis.setex(exact_key, effective_ttl, payload)

        index_key = self._index_key(scope=scope)
        await self._redis.zadd(index_key, {exact_key: time.time()})
        await self._redis.zremrangebyrank(index_key, 0, -(self._max_scan + 2))

        logger.debug(
            "query_cache: stored '%s' (ttl=%ss scope=%s)",
            query[:60],
            effective_ttl,
            self._scope_tag(scope),
        )

    # ------------------------------------------------------------------ #
    # Internals                                                            #
    # ------------------------------------------------------------------ #

    def _exact_key(self, query: str, *, scope: str) -> str:
        digest = hashlib.md5(f"{scope}\n{query}".encode("utf-8")).hexdigest()
        return f"{self._prefix}:{digest}"

    def _index_key(self, *, scope: str) -> str:
        return f"{self._prefix}:index:{self._scope_tag(scope)}"

    @staticmethod
    def _scope_tag(scope: str) -> str:
        if not scope:
            return "global"
        return hashlib.md5(scope.encode("utf-8")).hexdigest()

    async def _embed_query(self, query: str) -> np.ndarray:
        raw = await self._embedder.embed_dense_text([query])
        return self._to_query_vector(raw)

    @staticmethod
    def _to_query_vector(raw: Any) -> np.ndarray:
        arr = np.asarray(raw, dtype=np.float32)
        if arr.ndim == 1:
            return arr
        if arr.ndim == 2:
            if arr.shape[0] == 1:
                return arr[0]
            return np.mean(arr, axis=0, dtype=np.float32)
        if arr.ndim > 2:
            flat = arr.reshape(-1, arr.shape[-1])
            return np.mean(flat, axis=0, dtype=np.float32)
        return np.asarray([], dtype=np.float32)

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
        self, query_vec: np.ndarray, *, scope: str
    ) -> list[dict[str, Any]] | None:
        """Scan recent cache entries for a semantically similar query."""
        index_key = self._index_key(scope=scope)
        # Most recent entries first
        keys = await self._redis.zrevrange(index_key, 0, self._max_scan - 1)
        if not keys:
            return None

        best_results: list[dict[str, Any]] | None = None
        best_sim = float("-inf")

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
            try:
                cached_vec = np.asarray(entry.embedding, dtype=np.float32)
            except Exception:
                continue

            # Skip malformed or dimension-mismatched entries instead of
            # aborting semantic lookup for all candidates.
            if cached_vec.ndim != 1:
                cached_vec = cached_vec.reshape(-1)
            if query_vec.ndim != 1 or cached_vec.shape != query_vec.shape:
                continue

            try:
                sim = self._cosine_similarity(query_vec, cached_vec)
            except Exception:
                continue
            if sim >= self._threshold and sim > best_sim:
                best_sim = sim
                best_results = entry.results

        return best_results
