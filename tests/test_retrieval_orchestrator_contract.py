from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from app.core.llm import retrieval_orchestrator as ro


class BrokenEmbeddingProvider:
    async def embed_dense_text(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        raise RuntimeError("embedding unavailable")

    async def embed_sparse_text(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        return []


class StableEmbeddingProvider:
    async def embed_dense_text(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        return [[0.2, 0.8]]

    async def embed_sparse_text(self, texts: list[str]) -> list[list[float]]:
        _ = texts
        return []


class VectorProvider:
    def __init__(self) -> None:
        self.search_calls = 0

    async def base_exists(self, base_id: str) -> bool:
        _ = base_id
        return True

    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[dict[str, Any]]:
        _ = base_id, data, top_k
        self.search_calls += 1
        return []


class LowScoreVectorProvider(VectorProvider):
    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[dict[str, Any]]:
        _ = data, top_k
        self.search_calls += 1
        return [
            {
                "file_id": "low-score-file",
                "page_number": 1,
                "score": 0.2,
                "base_id": base_id,
            }
        ]


class MixedPageVectorProvider(VectorProvider):
    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[dict[str, Any]]:
        _ = data, top_k
        self.search_calls += 1
        return [
            {
                "file_id": "file-a",
                "page_number": "N/A",
                "score": 0.95,
                "base_id": base_id,
            },
            {
                "file_id": "file-a",
                "page_number": 4,
                "score": 0.90,
                "base_id": base_id,
            },
        ]


class WorkflowAwareVectorProvider(VectorProvider):
    def __init__(self, existing_bases: set[str]) -> None:
        super().__init__()
        self.existing_bases = set(existing_bases)

    async def base_exists(self, base_id: str) -> bool:
        return base_id in self.existing_bases

    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[dict[str, Any]]:
        _ = data, top_k
        self.search_calls += 1
        return [
            {
                "file_id": f"fresh-{base_id}",
                "page_number": 1,
                "score": 0.91,
                "base_id": base_id,
            }
        ]


class MetadataProvider:
    async def get_page_previews(
        self, refs: list[tuple[str, str, int]]
    ) -> dict[tuple[str, int], str]:
        _ = refs
        return {}


@pytest.mark.asyncio
async def test_perform_retrieval_embedding_failure_has_no_critical_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[str] = []
    vector_provider = VectorProvider()

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider, cache_scope
        return None

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        _ = query, results, redis_client, embedding_provider, cache_scope

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        _ = query, top_k
        return hits

    monkeypatch.setattr(ro, "get_embedding_provider", lambda: BrokenEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)
    monkeypatch.setattr(ro.logger, "error", lambda message, *a, **k: errors.append(str(message)))

    result = await ro.perform_retrieval(
        user_message="q",
        bases=[{"baseId": "base-a"}],
        top_k=5,
        score_threshold=0.5,
    )

    assert result.cut_score == []
    assert errors == []
    assert vector_provider.search_calls == 0


@pytest.mark.asyncio
async def test_perform_retrieval_cache_hit_skips_search_and_rerank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[str] = []
    vector_provider = VectorProvider()
    cached_hits = [
        {"file_id": "f1", "page_number": 3, "score": 0.9, "base_id": "base-a"},
        {"file_id": "f2", "page_number": 7, "score": 0.8, "base_id": "base-a"},
    ]

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider, cache_scope
        return cached_hits

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        raise RuntimeError("cache write should stay unused on cache hit")

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        raise RuntimeError("rerank should stay unused on cache hit")

    monkeypatch.setattr(ro, "get_embedding_provider", lambda: StableEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)
    monkeypatch.setattr(ro.logger, "error", lambda message, *a, **k: errors.append(str(message)))

    result = await ro.perform_retrieval(
        user_message="q",
        bases=[{"baseId": "base-a"}],
        top_k=1,
        score_threshold=0.5,
    )

    assert result.cut_score == cached_hits[:1]
    assert result.distinct_files == 1
    assert result.distinct_pages == 1
    assert vector_provider.search_calls == 0
    assert errors == []


@pytest.mark.asyncio
async def test_perform_retrieval_workflow_cache_hit_filters_stale_bases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_provider = WorkflowAwareVectorProvider(existing_bases={"base-a"})
    cached_hits = [
        {"file_id": "stale-file", "page_number": 5, "score": 0.95, "base_id": "base-b"},
        {"file_id": "good-file", "page_number": 2, "score": 0.92, "base_id": "base-a"},
    ]

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider, cache_scope
        return cached_hits

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        raise RuntimeError("cache write should stay unused for valid workflow cache hit")

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        raise RuntimeError("rerank should stay unused for workflow cache hit")

    monkeypatch.setattr(ro, "get_embedding_provider", lambda: StableEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)

    result = await ro.perform_retrieval(
        user_message="workflow-cache-filter",
        bases=[{"baseId": "base-a"}, {"baseId": "base-b"}],
        top_k=5,
        score_threshold=0.5,
        is_workflow=True,
    )

    assert result.cut_score == [cached_hits[1]]
    assert vector_provider.search_calls == 0


@pytest.mark.asyncio
async def test_perform_retrieval_workflow_cache_hit_all_stale_falls_back_to_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_provider = WorkflowAwareVectorProvider(existing_bases={"base-a"})
    cached_hits = [
        {"file_id": "stale-file", "page_number": 5, "score": 0.95, "base_id": "base-b"},
    ]

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider, cache_scope
        return cached_hits

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        _ = query, results, redis_client, embedding_provider, cache_scope

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        _ = query, top_k
        return hits

    monkeypatch.setattr(ro, "get_embedding_provider", lambda: StableEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)

    result = await ro.perform_retrieval(
        user_message="workflow-cache-miss-fallback",
        bases=[{"baseId": "base-a"}],
        top_k=5,
        score_threshold=0.5,
        is_workflow=True,
    )

    assert result.cut_score
    assert result.cut_score[0]["base_id"] == "base-a"
    assert vector_provider.search_calls == 1


@pytest.mark.asyncio
async def test_perform_retrieval_ignores_malformed_page_numbers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[str] = []
    vector_provider = MixedPageVectorProvider()

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider, cache_scope
        return None

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        _ = query, results, redis_client, embedding_provider, cache_scope

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        _ = query, top_k
        return hits

    monkeypatch.setattr(ro.settings, "rag_retrieval_mode", "dense", raising=False)
    monkeypatch.setattr(ro.settings, "rag_hybrid_enabled", False, raising=False)
    monkeypatch.setattr(ro, "get_embedding_provider", lambda: StableEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)
    monkeypatch.setattr(
        ro.logger, "error", lambda message, *a, **k: errors.append(str(message))
    )

    result = await ro.perform_retrieval(
        user_message="q",
        bases=[{"baseId": "base-a"}],
        top_k=5,
        score_threshold=0.1,
    )

    assert result.cut_score
    assert result.distinct_files == 1
    assert result.distinct_pages == 1
    assert errors == []


@pytest.mark.asyncio
async def test_perform_retrieval_builds_contextual_cache_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_scope: dict[str, Any] = {}
    vector_provider = VectorProvider()

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider
        seen_scope.update(json.loads(cache_scope))
        return None

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        _ = query, results, redis_client, embedding_provider, cache_scope

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        _ = query, top_k
        return hits

    monkeypatch.setattr(ro.settings, "rag_retrieval_mode", "dense", raising=False)
    monkeypatch.setattr(ro.settings, "rag_hybrid_enabled", False, raising=False)
    monkeypatch.setattr(ro.settings, "rag_rerank_enabled", True, raising=False)
    monkeypatch.setattr(ro.settings, "rag_rerank_type", "identity", raising=False)
    monkeypatch.setattr(ro.settings, "rag_default_score_threshold", 0.05, raising=False)
    monkeypatch.setattr(ro.settings, "rag_max_query_vecs", 128, raising=False)
    monkeypatch.setattr(ro.settings, "rag_embedding_provider", "httpx", raising=False)
    monkeypatch.setattr(
        ro.settings, "rag_vector_search_provider", "milvus_colpali_patch_maxsim", raising=False
    )
    monkeypatch.setattr(ro.settings, "embedding_model", "local_colqwen", raising=False)
    monkeypatch.setattr(ro.settings, "model_server_url", "http://model-server:8005", raising=False)
    monkeypatch.setattr(
        ro.settings,
        "rag_base_id_map_json",
        "{\"base-a\":\"collection_a\",\"base-b\":\"collection_b\"}",
        raising=False,
    )
    monkeypatch.setattr(ro.settings, "rag_rerank_initial_top_k", 150, raising=False)
    monkeypatch.setattr(ro.settings, "rag_rerank_final_top_k", 20, raising=False)
    monkeypatch.setattr(
        ro.settings,
        "rag_rerank_cross_encoder_model",
        "cross-encoder/ms-marco-MiniLM-L-6-v2",
        raising=False,
    )
    monkeypatch.setattr(
        ro.settings, "external_milvus_colpali_candidate_patches", 200, raising=False
    )
    monkeypatch.setattr(ro.settings, "external_milvus_colpali_max_pages", 50, raising=False)
    monkeypatch.setattr(
        ro.settings, "external_milvus_colpali_max_patches_per_page", 4096, raising=False
    )
    monkeypatch.setattr(ro, "get_embedding_provider", lambda: StableEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)

    await ro.perform_retrieval(
        user_message="scope test",
        bases=[{"baseId": "base-b"}, {"baseId": "base-a"}],
        top_k=7,
        score_threshold=0.3,
    )

    assert seen_scope["bases"] == ["base-a", "base-b"]
    assert seen_scope["mode"] == "dense"
    assert seen_scope["top_k"] == 7
    assert seen_scope["score_threshold"] == 0.3
    assert seen_scope["rerank_enabled"] is True
    assert seen_scope["rerank_type"] == "identity"
    assert seen_scope["default_score_threshold"] == 0.05
    assert seen_scope["max_query_vecs"] == 128
    assert seen_scope["embedding_provider"] == "httpx"
    assert seen_scope["vector_search_provider"] == "milvus_colpali_patch_maxsim"
    assert seen_scope["embedding_model"] == "local_colqwen"
    assert seen_scope["model_server_url"] == "http://model-server:8005"
    assert seen_scope["base_id_map_fingerprint"] == hashlib.sha256(
        "{\"base-a\":\"collection_a\",\"base-b\":\"collection_b\"}".encode("utf-8")
    ).hexdigest()


@pytest.mark.asyncio
async def test_perform_retrieval_skips_cache_write_when_threshold_relaxed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_set_calls: list[int] = []
    vector_provider = LowScoreVectorProvider()

    async def _cache_get(
        query: str,
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> list[dict[str, Any]] | None:
        _ = query, redis_client, embedding_provider, cache_scope
        return None

    async def _cache_set(
        query: str,
        results: list[dict[str, Any]],
        redis_client: Any,
        embedding_provider: Any,
        *,
        cache_scope: str = "",
    ) -> None:
        _ = query, results, redis_client, embedding_provider, cache_scope
        cache_set_calls.append(1)

    async def _rerank(
        query: str, hits: list[dict[str, Any]], top_k: int
    ) -> list[dict[str, Any]]:
        _ = query, top_k
        return hits

    monkeypatch.setattr(ro.settings, "rag_retrieval_mode", "dense", raising=False)
    monkeypatch.setattr(ro.settings, "rag_hybrid_enabled", False, raising=False)
    monkeypatch.setattr(ro.settings, "rag_default_score_threshold", 0.0, raising=False)
    monkeypatch.setattr(ro, "get_embedding_provider", lambda: StableEmbeddingProvider())
    monkeypatch.setattr(ro, "get_vector_search_provider", lambda: vector_provider)
    monkeypatch.setattr(ro, "get_metadata_provider", lambda: MetadataProvider())
    monkeypatch.setattr(ro, "maybe_cache_get", _cache_get)
    monkeypatch.setattr(ro, "maybe_cache_set", _cache_set)
    monkeypatch.setattr(ro, "maybe_rerank", _rerank)

    result = await ro.perform_retrieval(
        user_message="strict threshold query",
        bases=[{"baseId": "base-a"}],
        top_k=5,
        score_threshold=0.9,
    )

    assert result.threshold_relaxed is True
    assert result.cut_score
    assert cache_set_calls == []
