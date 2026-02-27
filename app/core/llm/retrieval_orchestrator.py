"""RAG retrieval orchestration for ChatService.

This module handles embedding, vector search, and candidate selection
for RAG-based chat operations.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, cast

from app.core.config import settings
from app.core.logging import logger
from app.core.embeddings import normalize_multivector, downsample_multivector
from app.core.rag.provider_registry import (
    get_embedding_provider,
    get_metadata_provider,
    get_vector_search_provider,
)
from app.core.rag.rag_pipeline import maybe_cache_get, maybe_cache_set, maybe_rerank
from app.retrieval.utils import sort_and_filter


@dataclass
class RetrievalResult:
    """Result of RAG retrieval operation."""

    cut_score: List[Dict[str, Any]] = field(default_factory=list)
    effective_score_threshold: float = 0.0
    threshold_relaxed: bool = False
    distinct_files: int = 0
    distinct_pages: int = 0
    t_embed_s: float = 0.0
    t_search_s: float = 0.0
    t_meta_s: float = 0.0
    rag_hits: int = 0
    file_used: List[Dict[str, Any]] = field(default_factory=list)
    user_images: List[Dict[str, Any]] = field(default_factory=list)
    evidence_block_hits: int = 0
    evidence_ledger: Any = None  # EvidenceLedger from app.retrieval.evidence_ledger


def select_retrieval_candidates(
    result_score: List[Dict[str, Any]],
    *,
    top_k: int,
    score_threshold: float,
) -> tuple[List[Dict[str, Any]], float, bool]:
    """Select and filter retrieval candidates based on score threshold.

    Args:
        result_score: Raw search results with scores
        top_k: Maximum number of results to return
        score_threshold: Minimum score threshold

    Returns:
        Tuple of (filtered_results, effective_threshold, was_threshold_relaxed)
    """
    sorted_score = sort_and_filter(result_score, min_score=score_threshold)
    effective_threshold = float(score_threshold)
    threshold_relaxed = False

    if not sorted_score and result_score and score_threshold > 0:
        relaxed_threshold = float(
            getattr(settings, "rag_default_score_threshold", 0.0)
        )
        relaxed_score = sort_and_filter(result_score, min_score=relaxed_threshold)
        if relaxed_score:
            sorted_score = relaxed_score
            effective_threshold = relaxed_threshold
            threshold_relaxed = True

    if not sorted_score and result_score:
        sorted_score = sort_and_filter(result_score, min_score=None)
        if sorted_score:
            effective_threshold = float("-inf")
            threshold_relaxed = True

    cut_score = sorted_score[:top_k]
    return cut_score, effective_threshold, threshold_relaxed


async def perform_retrieval(
    user_message: str,
    bases: List[Dict[str, Any]],
    top_k: int,
    score_threshold: float,
    is_workflow: bool = False,
) -> RetrievalResult:
    """Perform full RAG retrieval pipeline.

    This includes embedding generation, vector search, candidate selection,
    and metadata enrichment.

    Args:
        user_message: The user's query text
        bases: List of knowledge bases to search (each with baseId)
        top_k: Maximum number of results
        score_threshold: Minimum relevance score
        is_workflow: Whether this is a workflow context (affects logging)

    Returns:
        RetrievalResult with all retrieval data
    """
    result = RetrievalResult()
    result.effective_score_threshold = float(score_threshold)

    if not bases:
        return result

    result_score: List[Dict[str, Any]] = []

    try:
        embedding_provider = get_embedding_provider()
        vector_search_provider = get_vector_search_provider()
        metadata_provider = get_metadata_provider()

        # Generate query embeddings
        query_vecs = []
        nq_before = 0
        nq_after = 0

        try:
            t_start = time.perf_counter()
            query_embedding = await embedding_provider.embed_dense_text(
                [user_message]
            )
            query_vecs = normalize_multivector(query_embedding)
            nq_before = len(query_vecs)
            query_vecs = downsample_multivector(
                query_vecs, settings.rag_max_query_vecs
            )
            nq_after = len(query_vecs)
            result.t_embed_s += time.perf_counter() - t_start
        except Exception as e:
            logger.warning(f"RAG retrieval skipped (embedding failed): {e}")

        # Determine retrieval mode
        retrieval_mode = getattr(settings, "rag_retrieval_mode", "dense")
        if retrieval_mode == "dense" and getattr(
            settings, "rag_hybrid_enabled", False
        ):
            retrieval_mode = "hybrid"

        # Generate sparse embeddings if needed
        sparse_vecs = []
        sparse_query = None
        if query_vecs and retrieval_mode in [
            "hybrid",
            "sparse_then_rerank",
            "dual_then_rerank",
        ]:
            try:
                sparse_result = await embedding_provider.embed_sparse_text(
                    [user_message]
                )
                if sparse_result and len(sparse_result) > 0:
                    sparse_query = sparse_result[0]
                    if retrieval_mode == "hybrid":
                        sparse_vecs = [sparse_query] * len(query_vecs)
            except Exception as e:
                logger.warning(
                    f"Sparse embedding failed, falling back to dense-only: {e}"
                )

        # Check RAG cache
        _rag_redis = None
        try:
            from app.db.redis import redis as _redis_mgr
            _rag_redis = await _redis_mgr.get_redis_connection()
        except Exception:
            pass

        _cached_hits = await maybe_cache_get(
            user_message, _rag_redis, embedding_provider
        )
        if _cached_hits is not None:
            result_score = _cached_hits
            logger.debug("chat_service: RAG cache hit, skipping vector search")

        # Perform vector search
        if query_vecs and _cached_hits is None:
            if (
                retrieval_mode in ["sparse_then_rerank", "dual_then_rerank"]
                and sparse_query
            ):
                search_data = {
                    "mode": retrieval_mode,
                    "dense_vecs": query_vecs,
                    "sparse_query": sparse_query,
                }
            elif sparse_vecs:
                search_data = {
                    "dense_vecs": query_vecs,
                    "sparse_vecs": sparse_vecs,
                }
            else:
                search_data = query_vecs

            async def _search_single_base(base: dict) -> list:
                """Search a single KB, returning scores with base_id attached."""
                base_id = str(base.get("baseId") or "")
                if not base_id:
                    return []
                try:
                    if is_workflow:
                        if not await vector_search_provider.base_exists(base_id):
                            return []
                    scores = await vector_search_provider.search(
                        base_id=base_id, data=search_data, top_k=top_k
                    )
                    for score in scores:
                        score.setdefault("base_id", base_id)
                    return scores
                except Exception as e:
                    if is_workflow:
                        logger.debug(f"Base {base_id} search failed: {e}")
                    else:
                        logger.debug(
                            f"Base {base_id} not accessible or empty: {e}"
                        )
                    return []

            t_search_start = time.perf_counter()
            results_list = await asyncio.gather(
                *[_search_single_base(base) for base in bases],
                return_exceptions=True,
            )
            for res in results_list:
                if isinstance(res, list):
                    result_score.extend(res)
            result.t_search_s = time.perf_counter() - t_search_start

            # Select candidates
            cut_score, effective_threshold, threshold_relaxed = select_retrieval_candidates(
                result_score,
                top_k=top_k,
                score_threshold=score_threshold,
            )
            result.cut_score = cut_score
            result.effective_score_threshold = effective_threshold
            result.threshold_relaxed = threshold_relaxed

            if threshold_relaxed:
                logger.warning(
                    "RAG fallback: relaxed score_threshold from %.3f to %.3f due to zero candidates",
                    float(score_threshold),
                    float(effective_threshold),
                )

            result.distinct_files = len(
                {
                    str(s.get("file_id"))
                    for s in cut_score
                    if s.get("file_id") is not None
                }
            )
            result.distinct_pages = len(
                {
                    (str(file_id), int(page_num))
                    for s in cut_score
                    if (file_id := s.get("file_id")) is not None
                    and (page_num := s.get("page_number")) is not None
                }
            )

            # Dense fallback for hybrid modes
            if not cut_score and retrieval_mode in [
                "hybrid",
                "sparse_then_rerank",
                "dual_then_rerank",
            ]:
                dense_fallback_scores: List[Dict[str, Any]] = []

                async def _search_single_base_dense(base: dict) -> list:
                    base_id = str(base.get("baseId") or "")
                    if not base_id:
                        return []
                    try:
                        if is_workflow:
                            if not await vector_search_provider.base_exists(base_id):
                                return []
                        scores = await vector_search_provider.search(
                            base_id=base_id,
                            data=query_vecs,
                            top_k=top_k,
                        )
                        for score in scores:
                            score.setdefault("base_id", base_id)
                        return scores
                    except Exception:
                        return []

                t_dense_fallback_start = time.perf_counter()
                dense_results_list = await asyncio.gather(
                    *[_search_single_base_dense(base) for base in bases],
                    return_exceptions=True,
                )
                for res in dense_results_list:
                    if isinstance(res, list):
                        dense_fallback_scores.extend(res)
                result.t_search_s += time.perf_counter() - t_dense_fallback_start

                if dense_fallback_scores:
                    cut_score, effective_threshold, threshold_relaxed = select_retrieval_candidates(
                        dense_fallback_scores,
                        top_k=top_k,
                        score_threshold=score_threshold,
                    )
                    if cut_score:
                        result.cut_score = cut_score
                        result.effective_score_threshold = effective_threshold
                        result.threshold_relaxed = threshold_relaxed
                        logger.warning(
                            "RAG fallback: switched to dense-only retrieval after zero candidates in mode=%s",
                            retrieval_mode,
                        )
                        if threshold_relaxed:
                            logger.warning(
                                "RAG fallback: relaxed score_threshold from %.3f to %.3f during dense fallback",
                                float(score_threshold),
                                float(effective_threshold),
                            )
                        result.distinct_files = len(
                            {
                                str(file_id)
                                for s in cut_score
                                if (file_id := s.get("file_id")) is not None
                            }
                        )
                        result.distinct_pages = len(
                            {
                                (str(file_id), int(page_num))
                                for s in cut_score
                                if (file_id := s.get("file_id")) is not None
                                and (page_num := s.get("page_number")) is not None
                            }
                        )

            # Rerank and cache
            if cut_score:
                cut_score = await maybe_rerank(
                    user_message, cut_score, top_k=top_k
                )
                result.cut_score = cut_score

                if _cached_hits is None:
                    await maybe_cache_set(
                        user_message, cut_score, _rag_redis, embedding_provider
                    )

    except Exception as e:
        logger.error(f"Critical error in RAG retrieval block: {e}", exc_info=True)

    return result


async def enrich_with_metadata(
    cut_score: List[Dict[str, Any]],
    is_workflow: bool = False,
    evidence_ledger_injected: bool = False,
    top_k: int = 50,
    content: Optional[List[Dict[str, Any]]] = None,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], int, float, int]:
    """Enrich retrieval results with metadata and build content.

    Args:
        cut_score: Filtered search results
        is_workflow: Whether this is a workflow context
        evidence_ledger_injected: Whether evidence ledger was already injected
        top_k: Top K parameter for fallback text cap
        content: Optional content list to append text/image items to

    Returns:
        Tuple of (file_used, user_images, rag_hits, t_meta_s, evidence_block_hits)
    """
    from app.common.thesis_urls import build_thesis_page_image_url, build_thesis_pdf_url

    metadata_provider = get_metadata_provider()
    t_meta_s = 0.0
    rag_hits = 0
    evidence_block_hits = 0
    file_used: List[Dict[str, Any]] = []
    user_images: List[Dict[str, Any]] = []

    if not cut_score:
        return file_used, user_images, rag_hits, t_meta_s, evidence_block_hits

    t_start = time.perf_counter()
    try:
        preview_refs: List[tuple[str, str, int]] = []
        seen: set[tuple[str, int]] = set()
        for s in cut_score:
            base_id = str(s.get("base_id") or "")
            fid = s.get("file_id")
            pn = s.get("page_number")
            if not base_id or fid is None or pn is None:
                continue
            try:
                pn_i = int(pn)
            except Exception:
                logger.debug(
                    f"Failed to parse page_number={pn} for file_id={fid}",
                    exc_info=True,
                )
                continue
            key = (str(fid), pn_i)
            if key in seen:
                continue
            seen.add(key)
            preview_refs.append((base_id, str(fid), pn_i))

        previews_by_pair = (
            await metadata_provider.get_page_previews(preview_refs)
        )
    except Exception:
        logger.debug("Failed to fetch page previews", exc_info=True)
        previews_by_pair = {}

    file_infos = await metadata_provider.get_hit_asset_info(
        cut_score  # type: ignore[arg-type]
    )
    t_meta_s = time.perf_counter() - t_start

    fallback_text_used = 0
    fallback_text_cap = min(
        int(getattr(settings, "rag_fallback_text_cap", 20)),
        int(top_k) if top_k and top_k > 0 else int(getattr(settings, "rag_fallback_text_cap", 20)),
    )
    if evidence_ledger_injected:
        fallback_text_cap = 0

    for score, file_and_image_info in zip(cut_score, file_infos):
        if file_and_image_info.get("status") != "success":
            logger.warning(
                "RAG hit skipped (metadata mismatch): "
                f"base_id={score.get('base_id')} "
                f"file_id={score.get('file_id')} "
                f"image_id={score.get('image_id')} "
                f"page_number={score.get('page_number')}"
            )

            try:
                fid = str(score.get("file_id") or "")
                pn = int(score.get("page_number") or 0)
                if fid and pn > 0:
                    preview = previews_by_pair.get((fid, pn)) or ""
                    filename = score.get("filename") or fid

                    api_base = settings.api_version_url
                    thesis_pdf_url = build_thesis_pdf_url(api_base, file_id=fid)
                    thesis_image_url = build_thesis_page_image_url(
                        api_base,
                        file_id=fid,
                        page_number=pn,
                        dpi=150,
                    )

                    base_id = str(score.get("base_id") or "")
                    file_used.append(
                        {
                            "score": score.get("score", 0.0),
                            "knowledge_db_id": base_id or "thesis",
                            "file_name": filename,
                            "file_id": fid,
                            "page_number": pn,
                            "image_id": score.get("image_id"),
                            "text_preview": preview[:1200] if preview else "",
                            "image_url": thesis_image_url,
                            "file_url": thesis_pdf_url,
                        }
                    )
                    rag_hits += 1

                    if preview and fallback_text_used < fallback_text_cap and content is not None:
                        injected = preview[:1200]
                        content.append(
                            {
                                "type": "text",
                                "text": (
                                    f"[RAG Source] {filename} (page {pn})\n"
                                    f"{injected}"
                                ),
                            }
                        )
                        fallback_text_used += 1
            except Exception:
                logger.debug(
                    "Non-critical fallback text extraction failed",
                    exc_info=True,
                )
            continue

        fid = str(score.get("file_id") or "")
        pn = int(score.get("page_number") or 0)
        preview = ""
        try:
            preview = previews_by_pair.get((fid, pn)) or ""
        except Exception:
            logger.warning(
                "Failed to extract preview from score metadata",
                exc_info=True,
            )

        file_used.append(
            {
                "score": score["score"],
                "knowledge_db_id": file_and_image_info.get("knowledge_db_id")
                or str(score.get("base_id") or ""),
                "file_name": file_and_image_info.get("file_name")
                or score.get("filename")
                or fid,
                "file_id": score.get("file_id"),
                "page_number": score.get("page_number"),
                "image_id": score.get("image_id"),
                "text_preview": preview[:1200] if preview else "",
                "image_url": file_and_image_info.get("image_url", ""),
                "file_url": file_and_image_info.get("file_url", ""),
            }
        )
        if content is not None:
            content.append(
                {
                    "type": "image_url",
                    "image_url": file_and_image_info.get("image_ref"),
                }
            )
        user_images.append(
            {
                "type": "image_url",
                "image_url": file_and_image_info.get("image_ref"),
            }
        )
        rag_hits += 1

    return file_used, user_images, rag_hits, t_meta_s, evidence_block_hits
