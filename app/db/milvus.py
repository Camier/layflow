from pymilvus import (
    MilvusClient,
    DataType,
    MilvusException,
)
from pymilvus.client.search_result import Hit
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)
import json
import numpy as np
import concurrent.futures
import threading
import math
import time
import os
from collections import defaultdict
from app.core.config import settings
from app.core.logging import logger
from app.core.circuit_breaker import vector_db_circuit
from app.db.milvus_strategies import (
    RetrievalStrategy,
    DenseRetrievalStrategy,
    HybridRetrievalStrategy,
    SparseThenRerankStrategy,
    DualThenRerankStrategy,
    MaxSimEmbeddingListStrategy,
)

_TRUTHY = {"1", "true", "yes", "y", "on"}


def _env_flag(name: str) -> bool:
    return str(os.getenv(name, "")).strip().lower() in _TRUTHY


def _require_milvus_destructive_ok(operation: str, collection_name: str) -> None:
    """Guardrail against accidental collection drops.

    Dropping collections is irreversible. Allow it only when explicitly opted-in.
    """
    if _env_flag("MILVUS_ALLOW_DESTRUCTIVE"):
        return
    raise PermissionError(
        f"Refusing Milvus destructive operation: {operation}({collection_name}). "
        "Set MILVUS_ALLOW_DESTRUCTIVE=1 to allow collection drops."
    )


def _has_sparse_vectors(sparse_vecs):
    if not sparse_vecs:
        return False
    for vec in sparse_vecs:
        if isinstance(vec, dict):
            if vec:
                return True
        elif vec:
            return True
    return False


def _milvus_quote_str(value: str) -> str:
    """Return a Milvus filter-safe string literal.

    Milvus filter grammar accepts double-quoted string literals. Using JSON escaping avoids
    breaking the expression when values include apostrophes (e.g. "O'Donnell").
    """
    return json.dumps(str(value), ensure_ascii=True)


def _milvus_in_filter(field: str, values: list[str]) -> str:
    # Avoid single-quoted literals and manual escaping; use JSON-quoted strings.
    return f"{field} in [{', '.join(_milvus_quote_str(v) for v in values)}]"


def _iter_hits(items):
    for item in items or []:
        if isinstance(item, Hit):
            yield item
            continue
        if isinstance(item, (list, tuple)):
            for sub in item:
                yield sub
        else:
            yield item


def _hit_entity(hit):
    entity = {}
    if isinstance(hit, dict):
        entity = hit.get("entity") or {}
    else:
        entity = getattr(hit, "entity", None) or {}
        if not entity and hasattr(hit, "get"):
            try:
                entity = hit.get("entity") or {}
            except Exception:
                entity = {}
    # Handle double‑nested entity field (pymilvus 2.x returns entity dict with 'entity' key)
    # Treat entity as dict-like if it supports __getitem__
    if (
        hasattr(entity, "__getitem__")
        and "entity" in entity
        and isinstance(entity["entity"], dict)
    ):
        entity = entity["entity"]
    if isinstance(entity, list):
        if entity and isinstance(entity[0], dict):
            return entity[0]
        return {}
    # Return entity if it's a dict or dict-like (has __getitem__) else empty dict
    if hasattr(entity, "__getitem__"):
        return entity
    else:
        return {}


def _hit_score(hit) -> float:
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


class MilvusManager:
    def __init__(self):
        if not getattr(settings, "milvus_uri", ""):
            # Keep this failure at point-of-use rather than import-time (Settings is now optional).
            raise ValueError(
                "MILVUS_URI is required for Milvus vector DB operations but is empty. "
                "Set the MILVUS_URI environment variable (or settings.milvus_uri) before using Milvus."
            )
        self.client = MilvusClient(uri=settings.milvus_uri)
        self._loaded_collections = set()
        self._load_lock = threading.Lock()

    def _get_strategy(self, data) -> RetrievalStrategy:
        mode = None
        if isinstance(data, dict):
            mode = data.get("mode")

        if not mode:
            mode = settings.rag_retrieval_mode

        if mode == "hybrid":
            sparse_vecs = []
            dense_vecs = []
            if isinstance(data, dict):
                dense_vecs = data.get("dense_vecs") or data.get("data") or []
                sparse_vecs = data.get("sparse_vecs") or []
            else:
                dense_vecs = data

            has_sparse = _has_sparse_vectors(sparse_vecs)
            if not has_sparse:
                # Fallback to dense if configured for hybrid but no sparse data
                return DenseRetrievalStrategy(self)

            if len(sparse_vecs) != len(dense_vecs):
                return DenseRetrievalStrategy(self)

            return HybridRetrievalStrategy(self)

        if mode == "sparse_then_rerank":
            return SparseThenRerankStrategy(self)
        if mode == "dual_then_rerank":
            return DualThenRerankStrategy(self)
        if mode == "maxsim_embeddinglist":
            return MaxSimEmbeddingListStrategy(self)

        return DenseRetrievalStrategy(self)

    def delete_collection(self, collection_name: str):
        if not self.client.has_collection(collection_name):
            return False

        _require_milvus_destructive_ok("drop_collection", collection_name)
        self.client.drop_collection(collection_name)
        return True

    def delete_collections_bulk(self, collection_names: list):
        """
        Bulk delete multiple collections efficiently.

        Args:
            collection_names: List of collection names to delete

        Returns:
            Dict with deletion statistics
        """
        deleted_count = 0
        failed_collections = []

        for collection_name in collection_names:
            try:
                if self.client.has_collection(collection_name):
                    _require_milvus_destructive_ok("drop_collection", collection_name)
                    self.client.drop_collection(collection_name)
                    deleted_count += 1
            except Exception as e:
                failed_collections.append(
                    {"collection": collection_name, "error": str(e)}
                )

        return {
            "deleted_count": deleted_count,
            "total_requested": len(collection_names),
            "failed": failed_collections,
        }

    @vector_db_circuit
    def delete_files(self, collection_name: str, file_ids: list):
        if not file_ids:
            return {"deleted_count": 0}

        # Milvus filter syntax is sensitive; do not use single-quoted literals because some
        # servers/parsers reject escaping (and apostrophes are common in author names).
        filter = _milvus_in_filter("file_id", [str(fid) for fid in file_ids])
        res = self.client.delete(
            collection_name=collection_name,
            filter=filter,
        )
        return res

    def check_collection(self, collection_name: str):
        if self.client.has_collection(collection_name):
            return True
        else:
            return False

    def load_collection(self, collection_name: str):
        """Load collection into memory for search."""
        if not settings.rag_load_collection_once:
            self.client.load_collection(collection_name)
            return

        if collection_name in self._loaded_collections:
            return

        with self._load_lock:
            if collection_name in self._loaded_collections:
                return
            self.client.load_collection(collection_name)
            self._loaded_collections.add(collection_name)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(MilvusException),
    )
    def _hybrid_search_with_retry(
        self, collection_name, reqs, ranker, limit, output_fields
    ):
        return self.client.hybrid_search(
            collection_name, reqs, ranker, limit, output_fields=output_fields
        )

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(MilvusException),
    )
    def _search_with_retry(
        self, collection_name, data, anns_field, limit, output_fields, search_params
    ):
        return self.client.search(
            collection_name,
            data,
            anns_field=anns_field,
            limit=limit,
            output_fields=output_fields,
            search_params=search_params,
        )

    def create_collection(self, collection_name: str, dim: int = 128) -> None:
        if self.client.has_collection(collection_name):
            _require_milvus_destructive_ok("drop_collection", collection_name)
            self.client.drop_collection(collection_name)

        schema = self.client.create_schema(
            auto_id=True,
            enable_dynamic_fields=True,
        )
        schema.add_field(field_name="pk", datatype=DataType.INT64, is_primary=True)
        schema.add_field(field_name="vector", datatype=DataType.FLOAT_VECTOR, dim=dim)
        schema.add_field(
            field_name="sparse_vector", datatype=DataType.SPARSE_FLOAT_VECTOR
        )
        schema.add_field(
            field_name="image_id", datatype=DataType.VARCHAR, max_length=65535
        )
        schema.add_field(field_name="page_number", datatype=DataType.INT64)
        schema.add_field(
            field_name="file_id", datatype=DataType.VARCHAR, max_length=65535
        )

        self.client.create_collection(collection_name=collection_name, schema=schema)
        self._create_index(collection_name)

    def _create_index(self, collection_name):
        # Create an index on the vector field to enable fast similarity search.
        # Releases and drops any existing index before creating a new one with specified parameters.
        self.client.release_collection(collection_name=collection_name)
        self.client.drop_index(collection_name=collection_name, index_name="vector")
        self.client.drop_index(
            collection_name=collection_name, index_name="sparse_vector"
        )

        # Dense vector index
        index_params = self.client.prepare_index_params()
        index_params.add_index(
            field_name="vector",
            index_name="vector_index",
            index_type="HNSW",  # or any other index type you want
            metric_type="IP",  # or the appropriate metric type
            params={
                "M": settings.hnsw_m,
                "efConstruction": settings.hnsw_ef_construction,
            },  # Optimized for ethnopharmacology medical content
        )

        # Sparse vector index
        index_params.add_index(
            field_name="sparse_vector",
            index_name="sparse_vector_index",
            index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP",
            params={"drop_ratio_build": 0.2},
        )

        # Scalar indexes for fast filtering and deletion
        index_params.add_index(
            field_name="file_id",
            index_name="file_id_index",
            index_type="INVERTED",
        )
        index_params.add_index(
            field_name="image_id",
            index_name="image_id_index",
            index_type="INVERTED",
        )
        index_params.add_index(
            field_name="page_number",
            index_name="page_number_index",
            index_type="INVERTED",
        )

        self.client.create_index(
            collection_name=collection_name, index_params=index_params, sync=True
        )
        self.load_collection(collection_name)

    def ensure_pages_sparse_collection(self, patch_collection_name: str) -> str:
        """Ensure the page-level sparse sidecar collection exists.

        Creates {patch_collection_name}_pages_sparse if it doesn't exist.
        Returns the sidecar collection name.
        """
        sidecar_name = self._pages_sparse_collection_name(patch_collection_name)
        if self.client.has_collection(sidecar_name):
            return sidecar_name

        schema = self.client.create_schema(auto_id=False, enable_dynamic_fields=False)
        schema.add_field(
            field_name="page_id",
            datatype=DataType.VARCHAR,
            max_length=512,
            is_primary=True,
        )
        schema.add_field(
            field_name="sparse_vector",
            datatype=DataType.SPARSE_FLOAT_VECTOR,
        )
        schema.add_field(
            field_name="file_id",
            datatype=DataType.VARCHAR,
            max_length=65535,
        )
        schema.add_field(
            field_name="page_number",
            datatype=DataType.INT64,
        )
        schema.add_field(
            field_name="text_preview",
            datatype=DataType.VARCHAR,
            max_length=2000,
        )

        self.client.create_collection(collection_name=sidecar_name, schema=schema)

        index_params = self.client.prepare_index_params()
        index_params.add_index(
            field_name="sparse_vector",
            index_name="sparse_vector_index",
            index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP",
            params={"drop_ratio_build": 0.2},
        )
        index_params.add_index(
            field_name="file_id",
            index_name="file_id_index",
            index_type="INVERTED",
        )
        index_params.add_index(
            field_name="page_number",
            index_name="page_number_index",
            index_type="INVERTED",
        )
        index_params.add_index(
            field_name="page_id",
            index_name="page_id_index",
            index_type="INVERTED",
        )
        self.client.create_index(
            collection_name=sidecar_name, index_params=index_params, sync=True
        )
        self.load_collection(sidecar_name)
        logger.info(f"Created pages_sparse sidecar collection: {sidecar_name}")
        return sidecar_name

    @vector_db_circuit
    def search(self, collection_name, data, topk, return_timing: bool = False):
        """
        Perform multi-vector (MaxSim) search.

        NOTE: We keep the multimodal retrieval behavior (ColQwen page-image vectors)
        and only improve correctness/perf of the reranking stage.

        Args:
            collection_name: Name of collection to search
            data: Query vectors
            topk: Number of results to return (respected instead of hardcoded value)

        Returns:
            List of top-k search results with metadata
        """
        # Load collection if not already loaded
        self.load_collection(collection_name)

        if not data:
            # We construct a minimal empty timing dict if needed
            empty_timing = {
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
            return ([], empty_timing) if return_timing else []

        strategy = self._get_strategy(data)
        results, timing = strategy.search(collection_name, data, topk)

        return (results, timing) if return_timing else results

    def _resolve_actual_collection_name(self, collection_name: str) -> str:
        """Resolve Milvus alias -> underlying collection name (no-op if not an alias)."""
        try:
            desc = self.client.describe_collection(collection_name)
            if isinstance(desc, dict):
                actual = desc.get("collection_name")
                if actual:
                    return str(actual)
            return collection_name
        except Exception:
            logger.warning(
                f"Failed to resolve collection name for {collection_name}",
                exc_info=True,
            )
            return collection_name

    def _pages_sparse_collection_name(self, patch_collection_name: str) -> str:
        actual = self._resolve_actual_collection_name(patch_collection_name)
        return f"{actual}{settings.rag_pages_sparse_suffix}"

    def get_page_previews(
        self, patch_collection_name: str, pairs: list[tuple[str, int]]
    ) -> dict[tuple[str, int], str]:
        """Fetch page-level text previews from the sparse sidecar collection.

        Returns:
            Dict mapping (file_id, page_number) -> text_preview
        """
        if not pairs:
            return {}

        pages_coll = self._pages_sparse_collection_name(patch_collection_name)
        if not self.client.has_collection(pages_coll):
            return {}

        # Query by page_id because it is a single scalar key and has an inverted index.
        page_ids = [f"{fid}::{int(pn)}" for fid, pn in pairs]
        previews: dict[tuple[str, int], str] = {}

        def _chunks(seq, size):
            for i in range(0, len(seq), size):
                yield seq[i : i + size]

        for chunk in _chunks(page_ids, 100):
            flt = _milvus_in_filter("page_id", [str(x) for x in chunk])
            rows = self.client.query(
                pages_coll,
                filter=flt,
                limit=len(chunk),
                output_fields=["file_id", "page_number", "text_preview"],
            )
            for row in rows or []:
                fid = row.get("file_id")
                pn = row.get("page_number")
                if fid is None or pn is None:
                    continue
                try:
                    pn_i = int(pn)
                except Exception:
                    logger.warning(
                        f"Failed to parse page_number={pn} in get_page_previews for file_id={fid}",
                        exc_info=True,
                    )
                    continue
                previews[(str(fid), pn_i)] = str(row.get("text_preview") or "")

        return previews

    def _sparse_recall_pages(
        self, pages_sparse_collection: str, sparse_query: dict[int, float], limit: int
    ) -> list[tuple[str, int, float]]:
        """Sparse recall on page-level collection; returns [(file_id, page_number, score)]."""
        if not sparse_query:
            return []
        if not self.client.has_collection(pages_sparse_collection):
            return []

        self.load_collection(pages_sparse_collection)
        results = self._search_with_retry(
            pages_sparse_collection,
            data=[sparse_query],
            anns_field="sparse_vector",
            limit=int(limit),
            output_fields=["file_id", "page_number", "page_id"],
            search_params={"metric_type": "IP", "params": {"drop_ratio_search": 0.0}},
        )
        hits = (results or [[]])[0] if results else []
        out: list[tuple[str, int, float]] = []
        for hit in _iter_hits(hits):
            ent = _hit_entity(hit)
            fid = ent.get("file_id")
            pn = ent.get("page_number")
            if fid is None or pn is None:
                continue
            try:
                pn_i = int(pn)
            except Exception:
                logger.warning(
                    f"Failed to parse page_number={pn} in _sparse_recall_pages for file_id={fid}",
                    exc_info=True,
                )
                continue
            score = _hit_score(hit)
            out.append((str(fid), pn_i, score))
        return out

    def _dense_approx_recall_pages(
        self, patch_collection_name: str, dense_vecs, limit: int, ef_override=None
    ) -> list[tuple[str, int, float]]:
        """Dense recall on patch vectors; returns page-level approximate MaxSim scores."""
        if not dense_vecs:
            return []
        self.load_collection(patch_collection_name)
        ef_value = max(int(limit), settings.rag_ef_min)
        if ef_override is not None:
            try:
                ef_value = max(int(ef_value), int(limit), int(ef_override))
            except Exception:
                logger.debug(
                    f"Failed to parse ef_override={ef_override} in _dense_approx_recall_pages, keeping ef_value={ef_value}",
                    exc_info=True,
                )
                pass
        search_params = {"metric_type": "IP", "params": {"ef": ef_value}}
        results = self._search_with_retry(
            patch_collection_name,
            dense_vecs,
            anns_field="vector",
            limit=int(limit),
            output_fields=["file_id", "page_number", "image_id"],
            search_params=search_params,
        )

        approx_scores: dict[tuple[str, int], float] = {}
        for token_hits in results or []:
            best_per_page: dict[tuple[str, int], float] = {}
            for hit in _iter_hits(token_hits):
                ent = _hit_entity(hit)
                fid = ent.get("file_id")
                pn = ent.get("page_number")
                if fid is None or pn is None:
                    continue
                try:
                    pn_i = int(pn)
                except Exception:
                    logger.warning(
                        f"Failed to parse page_number={pn} in _dense_approx_recall_pages for file_id={fid}",
                        exc_info=True,
                    )
                    continue
                page_key = (str(fid), pn_i)
                dist = _hit_score(hit)
                prev = best_per_page.get(page_key)
                if prev is None or dist > prev:
                    best_per_page[page_key] = dist

            for page_key, best in best_per_page.items():
                approx_scores[page_key] = approx_scores.get(page_key, 0.0) + float(best)

        out = [
            (fid, pn, score)
            for (fid, pn), score in sorted(
                approx_scores.items(), key=lambda kv: kv[1], reverse=True
            )
        ]
        return out

    def _rrf_fuse(
        self,
        ranked_lists: list[list[tuple[str, int, float]]],
        k: int,
    ) -> dict[tuple[str, int], float]:
        fused: dict[tuple[str, int], float] = defaultdict(float)
        for lst in ranked_lists:
            for rank, (fid, pn, _score) in enumerate(lst, start=1):
                fused[(fid, pn)] += 1.0 / float(k + rank)
        return dict(fused)

    def _diversify_candidates(
        self,
        candidates: list[tuple[str, int, float]],
        topk: int,
    ) -> list[tuple[str, int, float]]:
        """Diversify by file_id while still allowing enough pages to satisfy topk.

        Strategy:
        - pick top N files (N = rag_diverse_file_limit)
        - for each selected file, keep up to P pages, where P ~= ceil(topk / N)
        """
        if not candidates:
            return []

        n_files = int(getattr(settings, "rag_diverse_file_limit", 20))
        if n_files <= 0:
            return candidates

        per_file_cap = int(getattr(settings, "rag_diverse_pages_per_file_cap", 3))
        per_file_pages = max(1, int(math.ceil(float(topk) / float(n_files))))
        per_file_pages = min(per_file_cap, per_file_pages)

        # Group pages by file_id, sorted by approx score
        by_file: dict[str, list[tuple[str, int, float]]] = defaultdict(list)
        for fid, pn, score in candidates:
            by_file[str(fid)].append((str(fid), int(pn), float(score)))
        for fid in list(by_file.keys()):
            by_file[fid].sort(key=lambda x: x[2], reverse=True)

        # Rank files by their best page score.
        files_ranked = sorted(
            [(fid, pages[0][2]) for fid, pages in by_file.items() if pages],
            key=lambda x: x[1],
            reverse=True,
        )
        selected_files = [fid for fid, _ in files_ranked[:n_files]]

        diversified: list[tuple[str, int, float]] = []
        for fid in selected_files:
            diversified.extend(by_file[fid][:per_file_pages])

        # Keep stable ordering by score.
        diversified.sort(key=lambda x: x[2], reverse=True)
        return diversified

    def _diversify_with_backfill(
        self,
        candidates: list[tuple[str, int, float]],
        topk: int,
    ) -> list[tuple[str, int, float]]:
        """Diversify but still guarantee up to topk candidates when possible.

        Diversification can intentionally cap pages-per-file. When that cap makes the
        result set smaller than topk, we backfill from the remaining ranked candidates
        (preserving the diversified head ordering).
        """
        if not candidates:
            return []

        diversified = self._diversify_candidates(candidates, topk=topk)
        if len(diversified) >= int(topk):
            return diversified[: int(topk)]

        seen: set[tuple[str, int]] = {(fid, int(pn)) for fid, pn, _s in diversified}
        out = list(diversified)
        for fid, pn, score in candidates:
            key = (str(fid), int(pn))
            if key in seen:
                continue
            out.append((str(fid), int(pn), float(score)))
            seen.add(key)
            if len(out) >= int(topk):
                break
        return out

    @staticmethod
    def _distinct_files(candidates: list[tuple[str, int, float]]) -> int:
        """Count distinct file_id in a (file_id, page_number, score) list."""
        return len({str(fid) for fid, _pn, _s in (candidates or [])})

    @staticmethod
    def _distinct_pages(candidates: list[tuple[str, int, float]]) -> int:
        """Count distinct (file_id, page_number) keys in a candidate list."""
        return len({(str(fid), int(pn)) for fid, pn, _s in (candidates or [])})

    def _fetch_file_vectors(
        self, collection_name: str, fid: str, pns: set[int], page_size: int
    ) -> list[dict]:
        """Fetch all patch vectors for a specific file and set of pages."""
        pn_list = ", ".join([str(int(pn)) for pn in sorted(pns)])
        filter_expr = (
            f"file_id == {_milvus_quote_str(str(fid))} && page_number in [{pn_list}]"
        )

        all_file_rows = []
        it = self.client.query_iterator(
            collection_name=collection_name,
            filter=filter_expr,
            output_fields=["vector", "image_id", "page_number", "file_id"],
            batch_size=page_size,
        )
        try:
            while True:
                batch = it.next()
                if not batch:
                    break
                all_file_rows.extend(batch)
        finally:
            it.close()
        return all_file_rows

    def _exact_rerank_pages(
        self,
        patch_collection_name: str,
        dense_vecs,
        candidate_pages: list[tuple[str, int, float]],
        topk: int,
        diversify: bool,
    ):
        empty_rerank_timing = {
            "vector_fetch_ms": 0.0,
            "maxsim_rerank_ms": 0.0,
            "n_pages_after_diversify": 0,
            "total_patch_vectors_fetched": 0,
            "bytes_fetched_estimate": 0,
        }
        if not candidate_pages:
            return [], empty_rerank_timing
        if diversify:
            if getattr(settings, "rag_debug_retrieval", False):
                logger.info(
                    "RAG(thesis): exact_rerank input candidates=%d distinct_pages=%d distinct_files=%d",
                    len(candidate_pages),
                    self._distinct_pages(candidate_pages),
                    self._distinct_files(candidate_pages),
                )
            candidate_pages = self._diversify_with_backfill(candidate_pages, topk=topk)
            if getattr(settings, "rag_debug_retrieval", False):
                logger.info(
                    "RAG(thesis): exact_rerank after diversify+backfill candidates=%d distinct_pages=%d distinct_files=%d topk=%d",
                    len(candidate_pages),
                    self._distinct_pages(candidate_pages),
                    self._distinct_files(candidate_pages),
                    int(topk),
                )

        # Group requested pages by file_id to keep Milvus filter small and correct for (file_id,page_number) pairs.
        pages_by_file: dict[str, set[int]] = defaultdict(set)
        for fid, pn, _score in candidate_pages:
            pages_by_file[str(fid)].add(int(pn))

        page_size = 1024
        all_rows: list[dict] = []

        t_fetch_start = time.perf_counter()

        max_workers = min(
            getattr(settings, "rag_vector_fetch_max_workers", 5), len(pages_by_file)
        )
        if max_workers < 1:
            max_workers = 1

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_fid = {
                executor.submit(
                    self._fetch_file_vectors,
                    patch_collection_name,
                    fid,
                    pns,
                    page_size,
                ): fid
                for fid, pns in pages_by_file.items()
            }
            for future in concurrent.futures.as_completed(future_to_fid):
                try:
                    rows = future.result()
                    all_rows.extend(rows)
                except Exception as exc:
                    fid = future_to_fid[future]
                    logger.error(f"Error fetching vectors for file {fid}: {exc}")

        # CRITICAL: Sort for determinism
        all_rows.sort(
            key=lambda row: (
                str(row.get("file_id", "")),
                int(row.get("page_number", 0)),
            )
        )

        vector_fetch_ms = (time.perf_counter() - t_fetch_start) * 1000.0

        if not all_rows:
            return [], {
                "vector_fetch_ms": float(vector_fetch_ms),
                "maxsim_rerank_ms": 0.0,
                "n_pages_after_diversify": len(candidate_pages),
                "total_patch_vectors_fetched": 0,
                "bytes_fetched_estimate": 0,
            }

        # Group vectors by page.
        docs_map: dict[tuple[str, int], dict] = {}
        for row in all_rows:
            fid = row.get("file_id")
            pn = row.get("page_number")
            if fid is None or pn is None:
                continue
            try:
                pn_i = int(pn)
            except Exception:
                logger.warning(
                    f"Failed to parse page_number={pn} in maxsim_rerank for file_id={fid}",
                    exc_info=True,
                )
                continue
            page_key = (str(fid), pn_i)
            entry = docs_map.get(page_key)
            if entry is None:
                entry = {
                    "vectors": [],
                    "metadata": {
                        "file_id": str(fid),
                        "page_number": pn_i,
                        # Representative patch id (debug only); do NOT treat as page id.
                        "image_id": row.get("image_id"),
                    },
                }
                docs_map[page_key] = entry
            entry["vectors"].append(row["vector"])

        query_vecs = np.asarray(dense_vecs, dtype=np.float32)

        t_rerank_start = time.perf_counter()
        scores = []
        for _page_key, doc_data in docs_map.items():
            if not doc_data["vectors"]:
                continue
            doc_vecs = np.asarray(doc_data["vectors"], dtype=np.float32)
            score = np.dot(query_vecs, doc_vecs.T).max(axis=1).sum()
            scores.append((float(score), doc_data["metadata"]))

        scores.sort(key=lambda x: x[0], reverse=True)
        maxsim_rerank_ms = (time.perf_counter() - t_rerank_start) * 1000.0

        results = [
            {
                "score": score,
                "image_id": metadata.get("image_id"),
                "file_id": metadata["file_id"],
                "page_number": metadata["page_number"],
            }
            for score, metadata in scores[: int(topk)]
        ]

        return results, {
            "vector_fetch_ms": float(vector_fetch_ms),
            "maxsim_rerank_ms": float(maxsim_rerank_ms),
            "n_pages_after_diversify": len(candidate_pages),
            "total_patch_vectors_fetched": len(all_rows),
            "bytes_fetched_estimate": len(all_rows) * 128 * 4,
        }

    @vector_db_circuit
    def insert(self, data, collection_name):
        # Insert ColQwen embeddings and metadata for a document into the collection.
        colqwen_vecs = [vec for vec in data["colqwen_vecs"]]
        sparse_vecs = data.get("sparse_vecs", [])
        seq_length = len(colqwen_vecs)

        # Handle sparse vectors - if not present, use empty dicts or None depending on requirement
        # But pymilvus requires the field to match schema if defined.
        # If input doesn't have sparse vectors, we might insert empty sparse vectors or handle separately.
        # For now, we assume if the collection has the field, we insert it.
        # Note: sparse vector format in pymilvus is usually dict {index: value}

        insert_data = []
        for i in range(seq_length):
            row = {
                "vector": colqwen_vecs[i],
                "image_id": data["image_id"],
                "page_number": data["page_number"],
                "file_id": data["file_id"],
            }
            # Add sparse vector if available for this token (unlikely for ColBERT)
            # or if provided at page level.
            # Assuming sparse_vecs matches colqwen_vecs length if provided,
            # OR we insert a dummy sparse vector if strict schema.
            # However, inserting "None" might fail if field is not nullable.
            # Best practice: Insert empty sparse vector {} if not present.
            if sparse_vecs and i < len(sparse_vecs):
                row["sparse_vector"] = sparse_vecs[i]
            else:
                row["sparse_vector"] = {}  # Empty sparse vector

            insert_data.append(row)

        self.client.insert(
            collection_name,
            insert_data,
        )

    def health_check(self) -> bool:
        """Check Milvus connection health."""
        try:
            # Simple check: list collections
            _ = self.client.list_collections()
            return True
        except Exception:
            logger.warning("Milvus health check failed", exc_info=True)
            return False


class _LazyMilvusManager:
    """Lazy wrapper around MilvusManager to avoid connecting at import time.

    Rationale:
    - Many modules import `milvus_client` for type/attribute access but do not
      actually need a live Milvus connection during import (notably unit tests).
    - Creating MilvusClient eagerly causes import-time failures when Milvus is
      not running, even if no code path uses it.
    """

    _inner: "MilvusManager | None" = None

    def _get_inner(self) -> "MilvusManager":
        if self._inner is None:
            self._inner = MilvusManager()
        return self._inner

    def __getattr__(self, name: str):
        return getattr(self._get_inner(), name)


milvus_client = _LazyMilvusManager()
