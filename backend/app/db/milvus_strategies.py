import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Tuple
from pymilvus import AnnSearchRequest
from pymilvus.client.search_result import Hit
import numpy as np

from app.core.config import settings
from app.core.logging import logger
# Avoid circular import by not importing MilvusManager directly
# from app.db.milvus import MilvusManager


def get_ranker(settings):
    from pymilvus import RRFRanker, WeightedRanker

    if settings.rag_hybrid_ranker == "rrf":
        return RRFRanker(k=settings.rag_hybrid_rrf_k)
    return WeightedRanker(
        settings.rag_hybrid_dense_weight,
        settings.rag_hybrid_sparse_weight,
    )


class RetrievalStrategy(ABC):
    """Abstract base class for retrieval strategies."""

    def __init__(self, manager: Any):
        self.manager = manager

    @abstractmethod
    def search(
        self, collection_name: str, data: Any, topk: int
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        """
        Execute search using the specific strategy.

        Returns:
            Tuple[List[Dict], Dict[str, Any]]: (results, timing_stats)
        """
        pass

    def _get_empty_timing(self) -> Dict[str, Any]:
        return {
            "candidate_gen_ms": 0.0,
            "vector_fetch_ms": 0.0,
            "maxsim_rerank_ms": 0.0,
            "total_search_ms": 0.0,
            "n_query_vecs_used": 0,
            "n_sparse_candidates": 0,
            "n_dense_candidates": 0,
            "n_fused_candidates": 0,
            "n_pages_after_diversify": 0,
            "total_patch_vectors_fetched": 0,
            "bytes_fetched_estimate": 0,
        }

    def _iter_hits(self, token_hits):
        for item in token_hits or []:
            logger.debug(f"_iter_hits item type: {type(item)}")
            if isinstance(item, Hit):
                yield item
                continue
            if isinstance(item, (list, tuple)):
                for sub in item:
                    yield sub
            elif hasattr(item, "__iter__") and not isinstance(item, (dict, str, bytes)):
                try:
                    for sub in item:
                        yield sub
                    continue
                except TypeError:
                    pass
            else:
                yield item

    def _extract_entity(self, hit: Any) -> Dict[str, Any]:
        logger.debug(f"_extract_entity hit type: {type(hit)}")
        entity: Any = {}
        if isinstance(hit, dict):
            entity = hit.get("entity") or {}
            logger.debug(f"hit is dict, entity from get: {entity}")
        else:
            logger.debug(f"hit is not dict, has get: {hasattr(hit, 'get')}")
            if hasattr(hit, "get"):
                try:
                    entity = hit.get("entity") or {}
                    logger.debug(f"hit.get('entity'): {entity}")
                except Exception:
                    entity = {}
                    logger.debug("hit.get raised exception")
            if not entity:
                entity = getattr(hit, "entity", None) or {}
                logger.debug(f"getattr(hit, 'entity'): {entity}")
            if not isinstance(entity, dict) and hasattr(entity, "get"):
                try:
                    nested = entity.get("entity")
                    if isinstance(nested, dict):
                        entity = nested
                        logger.debug(f"nested entity from entity.get: {entity}")
                except Exception:
                    pass
        # Handle double‑nested entity field (pymilvus 2.x returns entity dict with 'entity' key)
        if (
            isinstance(entity, dict)
            and "entity" in entity
            and isinstance(entity["entity"], dict)
        ):
            logger.debug(
                f"double‑nested entity detected, outer keys: {list(entity.keys())}"
            )
            entity = entity["entity"]
        logger.debug(f"final entity before list check: {entity}")
        if isinstance(entity, list):
            if entity and isinstance(entity[0], dict):
                logger.debug(f"entity is list, returning first dict: {entity[0]}")
                return entity[0]
            logger.debug("entity is empty list, returning {}")
            return {}
        result = entity if isinstance(entity, dict) else {}
        logger.debug(f"returning result: {result}")
        return result

    def _extract_score(self, hit: Any) -> float:
        distance = None
        score = None
        if isinstance(hit, dict):
            distance = hit.get("distance")
            score = hit.get("score")
        else:
            distance = getattr(hit, "distance", None)
            score = getattr(hit, "score", None)
            if distance is None and hasattr(hit, "get"):
                try:
                    distance = hit.get("distance")
                    score = hit.get("score")
                except Exception:
                    pass
        return float(distance if distance is not None else (score or 0.0))

    @staticmethod
    def _pool_dense_vectors(dense_vecs):
        """Pool token-level embeddings into single vector per query.

        Args:
            dense_vecs: List of embeddings, could be:
                - list[list[float]]: already pooled (n_queries, dim)
                - list[list[list[float]]]: token embeddings (n_queries, n_tokens, dim)

        Returns:
            list[list[float]]: pooled vectors, one per query
        """
        if not dense_vecs:
            return []

        # Check if we have token-level embeddings (nested 3 levels)
        if (
            isinstance(dense_vecs, list)
            and dense_vecs
            and isinstance(dense_vecs[0], list)
        ):
            if dense_vecs[0] and isinstance(dense_vecs[0][0], list):
                # Token embeddings: (n_queries, n_tokens, dim)
                pooled = []
                for query_tokens in dense_vecs:
                    # Convert to numpy array for efficient mean computation
                    tokens_array = np.asarray(query_tokens, dtype=np.float32)
                    # Mean across tokens (axis=0)
                    query_pooled = np.mean(tokens_array, axis=0).tolist()
                    pooled.append(query_pooled)
                return pooled

        # Already pooled or unknown format, return as-is
        return dense_vecs

    def _process_candidate_scores(self, results) -> Dict[Tuple[str, int], float]:
        """Helper to process raw Milvus results into page-level approximate scores."""
        logger.debug(f"_process_candidate_scores results type: {type(results)}")
        if results:
            logger.debug(f"results length: {len(results)}")
            logger.debug(f"first token_hits type: {type(results[0])}")
            if results[0]:
                logger.debug(f"first token_hits element type: {type(results[0][0])}")
        approx_scores: Dict[Tuple[str, int], float] = {}
        for token_hits in results or []:
            best_per_page: Dict[Tuple[str, int], float] = {}
            logger.debug(f"token_hits length: {len(token_hits)}")
            for hit in self._iter_hits(token_hits):
                entity = self._extract_entity(hit)
                fid = entity.get("file_id")
                pn = entity.get("page_number")
                if fid is None or pn is None:
                    continue
                try:
                    pn_i = int(pn)
                except Exception:
                    logger.debug(
                        f"Failed to parse page_number={pn} for file_id={fid}",
                        exc_info=True,
                    )
                    continue
                page_key = (str(fid), pn_i)
                dist = self._extract_score(hit)
                prev = best_per_page.get(page_key)
                if prev is None or dist > prev:
                    best_per_page[page_key] = float(dist)

            for page_key, best in best_per_page.items():
                approx_scores[page_key] = approx_scores.get(page_key, 0.0) + float(best)
        return approx_scores


class DenseRetrievalStrategy(RetrievalStrategy):
    """Standard dense retrieval: Dense ANN -> MaxSim Rerank."""

    def search(
        self, collection_name: str, data: Any, topk: int
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        dense_vecs = data
        ef_override = None
        if isinstance(data, dict):
            dense_vecs = data.get("dense_vecs") or data.get("data") or []
            ef_override = data.get("ef")

        dense_vecs = self._pool_dense_vectors(dense_vecs)

        if not dense_vecs:
            return [], self._get_empty_timing()

        t_candidate_start = time.perf_counter()

        search_limit = min(
            max(int(topk) * 10, settings.rag_search_limit_min),
            settings.rag_search_limit_cap,
        )
        ef_value = max(search_limit, settings.rag_ef_min)
        if ef_override is not None:
            try:
                ef_value = max(int(ef_value), int(search_limit), int(ef_override))
            except Exception:
                pass

        search_params = {"metric_type": "IP", "params": {"ef": ef_value}}

        results = self.manager._search_with_retry(
            collection_name,
            dense_vecs,
            anns_field="vector",
            limit=int(search_limit),
            output_fields=["image_id", "page_number", "file_id"],
            search_params=search_params,
        )

        approx_scores = self._process_candidate_scores(results)

        if not approx_scores:
            candidate_gen_ms = (time.perf_counter() - t_candidate_start) * 1000.0
            timing = self._get_empty_timing()
            timing["candidate_gen_ms"] = float(candidate_gen_ms)
            timing["total_search_ms"] = float(candidate_gen_ms)
            return [], timing

        candidate_pages_limit = min(
            max(int(topk) * 20, settings.rag_search_limit_min),
            settings.rag_candidate_images_cap,
        )
        candidate_pages = [
            (fid, pn, score)
            for (fid, pn), score in sorted(
                approx_scores.items(), key=lambda kv: kv[1], reverse=True
            )[:candidate_pages_limit]
        ]

        candidate_gen_ms = (time.perf_counter() - t_candidate_start) * 1000.0
        results, rerank_timing = self.manager._exact_rerank_pages(
            patch_collection_name=collection_name,
            dense_vecs=dense_vecs,
            candidate_pages=candidate_pages,
            topk=int(topk),
            diversify=True,
        )

        vector_fetch_ms = float(rerank_timing.get("vector_fetch_ms", 0.0))
        maxsim_rerank_ms = float(rerank_timing.get("maxsim_rerank_ms", 0.0))
        timing = {
            "candidate_gen_ms": float(candidate_gen_ms),
            "vector_fetch_ms": vector_fetch_ms,
            "maxsim_rerank_ms": maxsim_rerank_ms,
            "total_search_ms": float(
                candidate_gen_ms + vector_fetch_ms + maxsim_rerank_ms
            ),
            "n_query_vecs_used": len(dense_vecs),
            "n_sparse_candidates": 0,
            "n_dense_candidates": len(candidate_pages),
            "n_fused_candidates": 0,
            "n_pages_after_diversify": int(
                rerank_timing.get("n_pages_after_diversify", 0)
            ),
            "total_patch_vectors_fetched": int(
                rerank_timing.get("total_patch_vectors_fetched", 0)
            ),
            "bytes_fetched_estimate": int(
                rerank_timing.get("bytes_fetched_estimate", 0)
            ),
        }
        return results, timing


class HybridRetrievalStrategy(RetrievalStrategy):
    """Hybrid retrieval: (Dense + Sparse) ANN -> MaxSim Rerank."""

    def search(
        self, collection_name: str, data: Any, topk: int
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        dense_vecs = []
        sparse_vecs = []
        if isinstance(data, dict):
            dense_vecs = data.get("dense_vecs") or data.get("data") or []
            sparse_vecs = data.get("sparse_vecs") or []

        dense_vecs = self._pool_dense_vectors(dense_vecs)

        if not dense_vecs:
            return [], self._get_empty_timing()

        t_candidate_start = time.perf_counter()

        search_limit = min(
            max(int(topk) * 10, settings.rag_search_limit_min),
            settings.rag_search_limit_cap,
        )
        ef_value = max(search_limit, settings.rag_ef_min)
        # ef_override logic could be added here if needed, but wasn't explicit in the 'use_hybrid' block of original code
        # implicitly it uses defaults for hybrid usually

        search_params = {"metric_type": "IP", "params": {"ef": ef_value}}

        dense_req = AnnSearchRequest(
            data=dense_vecs,
            anns_field="vector",
            param=search_params,
            limit=int(search_limit),
        )
        sparse_req = AnnSearchRequest(
            data=sparse_vecs,
            anns_field="sparse_vector",
            param={"metric_type": "IP", "params": {"drop_ratio_search": 0.0}},
            limit=int(search_limit),
        )
        results = self.manager._hybrid_search_with_retry(
            collection_name,
            [dense_req, sparse_req],
            get_ranker(settings),
            limit=int(search_limit),
            output_fields=["image_id", "page_number", "file_id"],
        )

        approx_scores = self._process_candidate_scores(results)

        if not approx_scores:
            candidate_gen_ms = (time.perf_counter() - t_candidate_start) * 1000.0
            timing = self._get_empty_timing()
            timing["candidate_gen_ms"] = float(candidate_gen_ms)
            timing["total_search_ms"] = float(candidate_gen_ms)
            return [], timing

        candidate_pages_limit = min(
            max(int(topk) * 20, settings.rag_search_limit_min),
            settings.rag_candidate_images_cap,
        )
        candidate_pages = [
            (fid, pn, score)
            for (fid, pn), score in sorted(
                approx_scores.items(), key=lambda kv: kv[1], reverse=True
            )[:candidate_pages_limit]
        ]

        candidate_gen_ms = (time.perf_counter() - t_candidate_start) * 1000.0
        results, rerank_timing = self.manager._exact_rerank_pages(
            patch_collection_name=collection_name,
            dense_vecs=dense_vecs,
            candidate_pages=candidate_pages,
            topk=int(topk),
            diversify=True,
        )

        # Populate timing (similar to Dense but could tag n_sparse_candidates if we had that info easily,
        # but hybrid merges them so we treat them as dense_candidates in output for consistency with original)
        vector_fetch_ms = float(rerank_timing.get("vector_fetch_ms", 0.0))
        maxsim_rerank_ms = float(rerank_timing.get("maxsim_rerank_ms", 0.0))
        timing = {
            "candidate_gen_ms": float(candidate_gen_ms),
            "vector_fetch_ms": vector_fetch_ms,
            "maxsim_rerank_ms": maxsim_rerank_ms,
            "total_search_ms": float(
                candidate_gen_ms + vector_fetch_ms + maxsim_rerank_ms
            ),
            "n_query_vecs_used": len(dense_vecs),
            "n_sparse_candidates": 0,  # Mixed
            "n_dense_candidates": len(candidate_pages),
            "n_fused_candidates": 0,
            "n_pages_after_diversify": int(
                rerank_timing.get("n_pages_after_diversify", 0)
            ),
            "total_patch_vectors_fetched": int(
                rerank_timing.get("total_patch_vectors_fetched", 0)
            ),
            "bytes_fetched_estimate": int(
                rerank_timing.get("bytes_fetched_estimate", 0)
            ),
        }
        return results, timing


class BaseSparseRerankStrategy(RetrievalStrategy):
    """Base class for sparse/dual strategies sharing common logic."""

    @staticmethod
    def _coerce_inputs(data: Any) -> tuple[list[Any], dict[int, float], Any]:
        if isinstance(data, dict):
            dense_vecs = data.get("dense_vecs") or data.get("data") or []
            sparse_query = data.get("sparse_query") or {}
            ef_override = data.get("ef")
        else:
            dense_vecs = data or []
            sparse_query = {}
            ef_override = None

        # Flatten nested query dimension: if dense_vecs is list of list of list (n_queries, n_tokens, dim)
        # and there is exactly one query, extract token vectors.
        if dense_vecs and isinstance(dense_vecs, list):
            # Check if first element is list of lists (token vectors)
            if (
                len(dense_vecs) == 1
                and isinstance(dense_vecs[0], list)
                and dense_vecs[0]
                and isinstance(dense_vecs[0][0], list)
            ):
                dense_vecs = dense_vecs[0]  # remove outer query dimension
        # Pool token-level embeddings into single vector per query
        dense_vecs = RetrievalStrategy._pool_dense_vectors(dense_vecs)
        return dense_vecs, sparse_query, ef_override

    def _execute_strategy(
        self,
        collection_name: str,
        dense_vecs: List[float],
        sparse_query: Dict[int, float],
        topk: int,
        mode: str,
        ef_override: Any = None,
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        if not dense_vecs:
            return [], self._get_empty_timing()

        t_candidate_start = time.perf_counter()
        n_query_vecs_used = len(dense_vecs)

        pages_sparse_coll = self.manager._pages_sparse_collection_name(collection_name)

        sparse_limit = min(
            max(topk * 10, settings.rag_search_limit_min),
            settings.rag_search_limit_cap,
        )
        dense_limit = min(
            max(topk * 10, settings.rag_search_limit_min),
            settings.rag_search_limit_cap,
        )

        sparse_ranked = self.manager._sparse_recall_pages(
            pages_sparse_collection=pages_sparse_coll,
            sparse_query=sparse_query,
            limit=sparse_limit,
        )

        if getattr(settings, "rag_debug_retrieval", False):
            logger.info(
                "RAG(thesis): mode=%s topk=%d sparse_limit=%d sparse_candidates=%d sparse_distinct_files=%d",
                str(mode),
                int(topk),
                int(sparse_limit),
                len(sparse_ranked),
                self.manager._distinct_files(sparse_ranked),
            )

        n_sparse_candidates = len(sparse_ranked)
        n_dense_candidates = 0
        n_fused_candidates = 0
        candidates = []

        if mode == "sparse_then_rerank":
            candidates = sparse_ranked
            n_fused_candidates = len(candidates)

        elif mode == "dual_then_rerank":
            if not sparse_ranked:
                # Fallback to dense if sparse missing
                candidates = self.manager._dense_approx_recall_pages(
                    patch_collection_name=collection_name,
                    dense_vecs=dense_vecs,
                    limit=dense_limit,
                    ef_override=ef_override,
                )
                n_dense_candidates = len(candidates)
                n_fused_candidates = len(candidates)
                if getattr(settings, "rag_debug_retrieval", False):
                    logger.info(
                        "RAG(thesis): dense_fallback dense_limit=%d dense_candidates=%d dense_distinct_files=%d",
                        int(dense_limit),
                        len(candidates),
                        self.manager._distinct_files(candidates),
                    )
            else:
                dense_ranked = self.manager._dense_approx_recall_pages(
                    patch_collection_name=collection_name,
                    dense_vecs=dense_vecs,
                    limit=dense_limit,
                    ef_override=ef_override,
                )
                n_dense_candidates = len(dense_ranked)

                if getattr(settings, "rag_debug_retrieval", False):
                    logger.info(
                        "RAG(thesis): dense_stage dense_limit=%d dense_candidates=%d dense_distinct_files=%d",
                        int(dense_limit),
                        len(dense_ranked),
                        self.manager._distinct_files(dense_ranked),
                    )

                fused = self.manager._rrf_fuse(
                    ranked_lists=[sparse_ranked, dense_ranked],
                    k=int(getattr(settings, "rag_hybrid_rrf_k", 60)),
                )
                candidates = [
                    (fid, pn, score)
                    for (fid, pn), score in sorted(
                        fused.items(), key=lambda kv: kv[1], reverse=True
                    )
                ]
                n_fused_candidates = len(candidates)
                if getattr(settings, "rag_debug_retrieval", False):
                    logger.info(
                        "RAG(thesis): fused_candidates=%d fused_distinct_files=%d",
                        len(candidates),
                        self.manager._distinct_files(candidates),
                    )

        # Cap candidates
        candidates = candidates[
            : int(getattr(settings, "rag_candidate_images_cap", 120))
        ]

        if getattr(settings, "rag_debug_retrieval", False):
            logger.info(
                "RAG(thesis): capped_candidates=%d cap=%d distinct_files=%d",
                len(candidates),
                int(getattr(settings, "rag_candidate_images_cap", 120)),
                self.manager._distinct_files(candidates),
            )

        candidate_gen_ms = (time.perf_counter() - t_candidate_start) * 1000.0
        results, rerank_timing = self.manager._exact_rerank_pages(
            patch_collection_name=collection_name,
            dense_vecs=dense_vecs,
            candidate_pages=candidates,
            topk=topk,
            diversify=True,
        )

        vector_fetch_ms = float(rerank_timing.get("vector_fetch_ms", 0.0))
        maxsim_rerank_ms = float(rerank_timing.get("maxsim_rerank_ms", 0.0))

        timing = {
            "candidate_gen_ms": float(candidate_gen_ms),
            "vector_fetch_ms": vector_fetch_ms,
            "maxsim_rerank_ms": maxsim_rerank_ms,
            "total_search_ms": float(
                candidate_gen_ms + vector_fetch_ms + maxsim_rerank_ms
            ),
            "n_query_vecs_used": n_query_vecs_used,
            "n_sparse_candidates": n_sparse_candidates,
            "n_dense_candidates": n_dense_candidates,
            "n_fused_candidates": n_fused_candidates,
            "n_pages_after_diversify": int(
                rerank_timing.get("n_pages_after_diversify", 0)
            ),
            "total_patch_vectors_fetched": int(
                rerank_timing.get("total_patch_vectors_fetched", 0)
            ),
            "bytes_fetched_estimate": int(
                rerank_timing.get("bytes_fetched_estimate", 0)
            ),
        }
        return results, timing


class SparseThenRerankStrategy(BaseSparseRerankStrategy):
    """Sparse page recall -> MaxSim Rerank."""

    def search(
        self, collection_name: str, data: Any, topk: int
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        dense_vecs, sparse_query, ef_override = self._coerce_inputs(data)

        return self._execute_strategy(
            collection_name,
            dense_vecs,
            sparse_query,
            topk,
            mode="sparse_then_rerank",
            ef_override=ef_override,
        )


class DualThenRerankStrategy(BaseSparseRerankStrategy):
    """Dual recall (Sparse + Dense) -> Fuse -> MaxSim Rerank."""

    def search(
        self, collection_name: str, data: Any, topk: int
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        dense_vecs, sparse_query, ef_override = self._coerce_inputs(data)

        return self._execute_strategy(
            collection_name,
            dense_vecs,
            sparse_query,
            topk,
            mode="dual_then_rerank",
            ef_override=ef_override,
        )


class MaxSimEmbeddingListStrategy(RetrievalStrategy):
    """Server-side MaxSim via Milvus 2.6 EmbeddingList (1 row per page)."""

    def search(
        self, collection_name: str, data: Any, topk: int
    ) -> Tuple[List[Dict], Dict[str, Any]]:
        from pymilvus.client.embedding_list import EmbeddingList

        dense_vecs = data
        if isinstance(data, dict):
            dense_vecs = data.get("dense_vecs") or data.get("data") or []

        dense_vecs = self._pool_dense_vectors(dense_vecs)

        if not dense_vecs:
            return [], self._get_empty_timing()

        t_start = time.perf_counter()

        # Determine EmbeddingList collection name
        el_collection = settings.rag_embeddinglist_collection
        if not el_collection:
            el_collection = collection_name + "_el"

        # Wrap query vectors in EmbeddingList
        el = EmbeddingList(dense_vecs)

        # Server-side MaxSim search
        metric_type = settings.rag_embeddinglist_metric  # MAX_SIM_IP or MAX_SIM_COSINE
        results = self.manager._search_with_retry(
            el_collection,
            [el],
            anns_field="patches[vector]",  # STRUCT field path for EmbeddingList
            limit=int(topk),
            output_fields=["file_id", "page_number", "image_id"],
            search_params={"metric_type": metric_type},
        )

        # Process results — MUST match DenseRetrievalStrategy output format
        output = []
        for hits in results or []:
            for hit in self._iter_hits(hits):
                entity = self._extract_entity(hit)
                output.append(
                    {
                        "score": self._extract_score(hit),
                        "file_id": entity.get("file_id"),
                        "page_number": entity.get("page_number"),
                        "image_id": entity.get("image_id"),
                    }
                )

        total_ms = (time.perf_counter() - t_start) * 1000.0
        timing = self._get_empty_timing()
        timing["maxsim_rerank_ms"] = total_ms  # All done server-side
        timing["total_search_ms"] = total_ms
        timing["n_query_vecs_used"] = len(dense_vecs)
        return output, timing
