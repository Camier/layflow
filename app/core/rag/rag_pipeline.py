"""Unified RAG pipeline with optional caching and reranking.

This module provides a thin orchestration layer that wraps the existing
provider-based retrieval with:

  1. Semantic query caching (SemanticQueryCache)
  2. Post-retrieval reranking (RerankingPipeline)

It is designed to be used as an *opt-in* enhancement to ChatService without
modifying the existing retrieval logic.  ChatService can call
``RagPipeline.retrieve_with_enhancements()`` instead of calling providers
directly.

Configuration (via settings / env vars):
  RAG_CACHE_ENABLED=true          Enable semantic query cache
  RAG_CACHE_TTL=3600              Cache TTL in seconds
  RAG_CACHE_SIMILARITY=0.95       Semantic similarity threshold
  RAG_RERANK_ENABLED=false        Enable post-retrieval reranking
  RAG_RERANK_TYPE=identity        Reranker type: identity|cross_encoder|cohere
  RAG_RERANK_INITIAL_TOP_K=150    Candidates to retrieve before reranking
  RAG_RERANK_FINAL_TOP_K=20       Final results after reranking
"""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.core.logging import logger
from app.core.rag.reranking_pipeline import (
    CohereReranker,
    CrossEncoderReranker,
    IdentityReranker,
    RerankingPipeline,
)


def _build_reranker() -> RerankingPipeline:
    """Build a RerankingPipeline from current settings."""
    rerank_type = (
        getattr(settings, "rag_rerank_type", "identity") or "identity"
    ).lower()
    initial_k = int(getattr(settings, "rag_rerank_initial_top_k", 150))
    final_k = int(getattr(settings, "rag_rerank_final_top_k", 20))

    if rerank_type == "cross_encoder":
        model = getattr(
            settings,
            "rag_rerank_cross_encoder_model",
            CrossEncoderReranker.DEFAULT_MODEL,
        )
        reranker = CrossEncoderReranker(model_name=model)
    elif rerank_type == "cohere":
        api_key = getattr(settings, "cohere_api_key", "") or ""
        if not api_key:
            logger.warning(
                "rag_pipeline: cohere reranker selected but COHERE_API_KEY not set; falling back to identity"
            )
            reranker = IdentityReranker()
        else:
            reranker = CohereReranker(api_key=api_key)
    else:
        reranker = IdentityReranker()

    return RerankingPipeline(
        reranker=reranker, initial_top_k=initial_k, final_top_k=final_k
    )


async def maybe_rerank(
    query: str,
    hits: list[dict[str, Any]],
    top_k: int,
) -> list[dict[str, Any]]:
    """Optionally rerank ``hits`` if reranking is enabled in settings.

    This is a convenience wrapper for ChatService.  If reranking is disabled
    (default), it returns ``hits[:top_k]`` unchanged.

    Args:
        query: The user query string.
        hits: VectorSearchHit dicts from the retrieval stage.
        top_k: Desired number of final results.

    Returns:
        List of VectorSearchHit dicts, reranked if enabled.
    """
    rerank_enabled = bool(getattr(settings, "rag_rerank_enabled", False))
    if not rerank_enabled or not hits:
        return hits[:top_k]

    pipeline = _build_reranker()
    candidates = RerankingPipeline.hits_to_candidates(hits)
    reranked = await pipeline.rerank(query, candidates, top_k=top_k)
    result = RerankingPipeline.candidates_to_hits(reranked)
    logger.debug(f"rag_pipeline: reranked {len(hits)} -> {len(result)} hits")
    return result


async def maybe_cache_get(
    query: str,
    redis_client: Any,
    embedding_provider: Any,
    *,
    cache_scope: str = "",
) -> list[dict[str, Any]] | None:
    """Check the semantic query cache.  Returns None on miss or if disabled."""
    cache_enabled = bool(getattr(settings, "rag_cache_enabled", False))
    if not cache_enabled:
        return None
    try:
        from app.core.rag.query_cache import SemanticQueryCache

        threshold = float(getattr(settings, "rag_cache_similarity", 0.95))
        cache = SemanticQueryCache(
            redis_client=redis_client,
            embedding_provider=embedding_provider,
            similarity_threshold=threshold,
        )
        if cache_scope:
            return await cache.get_scoped(query, scope=cache_scope)
        return await cache.get(query)
    except Exception as exc:
        logger.debug(f"rag_pipeline: cache get failed: {exc}")
        return None


async def maybe_cache_set(
    query: str,
    results: list[dict[str, Any]],
    redis_client: Any,
    embedding_provider: Any,
    *,
    cache_scope: str = "",
) -> None:
    """Store results in the semantic query cache if enabled."""
    cache_enabled = bool(getattr(settings, "rag_cache_enabled", False))
    if not cache_enabled:
        return
    try:
        from app.core.rag.query_cache import SemanticQueryCache

        ttl = int(getattr(settings, "rag_cache_ttl", 3600))
        threshold = float(getattr(settings, "rag_cache_similarity", 0.95))
        cache = SemanticQueryCache(
            redis_client=redis_client,
            embedding_provider=embedding_provider,
            similarity_threshold=threshold,
            default_ttl=ttl,
        )
        if cache_scope:
            await cache.set_scoped(query, results, scope=cache_scope)
            return
        await cache.set(query, results)
    except Exception as exc:
        logger.debug(f"rag_pipeline: cache set failed: {exc}")
