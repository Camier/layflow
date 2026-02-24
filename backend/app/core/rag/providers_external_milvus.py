"""External-store providers backed by Milvus collections (host/native).

These providers exist to decouple the workflow engine from the Layra stack
schemas (Mongo/MinIO metadata). They are "real data only" and talk directly to
Milvus using pymilvus.

Primary use cases:
- Use an existing ColPali patch collection (patch-level vectors) and compute
  page-level MaxSim reranking at query time.
- Fetch page-level `text_preview` values from a pages_sparse collection without
  requiring Mongo.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, cast

import numpy as np

from app.core.config import settings
from app.core.logging import logger
from app.core.rag.providers import (
    HitAssetInfo,
    MetadataProvider,
    VectorSearchHit,
    VectorSearchProvider,
)


def _json_quote(value: str) -> str:
    # Safe quoting for Milvus boolean expressions.
    return json.dumps(value, ensure_ascii=False)


_MILVUS_COLLECTION_RE = re.compile(r"^[A-Za-z0-9_]+$")


def _looks_like_milvus_collection_name(value: str) -> bool:
    # Milvus collection names can only contain numbers, letters and underscores.
    # Workflow baseIds are often UUID-ish and may contain '-' which would make
    # Milvus reject them; avoid calling has_collection() with invalid names.
    if not value:
        return False
    return bool(_MILVUS_COLLECTION_RE.match(value))


def _parse_base_id_map() -> dict[str, Any]:
    """Parse settings.rag_base_id_map_json as a dict.

    This is used to map workflow baseIds (often UUID-ish strings) to the actual
    external store identifiers, typically Milvus collection names.
    """
    raw = (getattr(settings, "rag_base_id_map_json", "") or "").strip()
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
    except Exception as e:
        logger.warning(f"Invalid RAG_BASE_ID_MAP_JSON (must be JSON object): {e}")
        return {}
    if not isinstance(obj, dict):
        logger.warning(
            "Invalid RAG_BASE_ID_MAP_JSON (expected JSON object at top-level)"
        )
        return {}
    out: dict[str, Any] = {}
    for k, v in obj.items():
        if not isinstance(k, str) or not k.strip():
            continue
        out[k.strip()] = v
    return out


def _resolve_milvus_collection_for_base_id(base_id: str) -> str | None:
    """Resolve a workflow baseId to a Milvus collection name (external mode).

    Resolution order:
    1) If base_id itself exists as a collection name, use it as-is.
    2) If RAG_BASE_ID_MAP_JSON maps base_id -> string, treat that string as the collection name.
    3) If RAG_BASE_ID_MAP_JSON maps base_id -> object, read 'milvus_patch_collection'.
    4) If EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION is configured, use it as a default fallback.
    """
    from pymilvus import connections, utility

    if not base_id:
        return None

    connections.connect("default", uri=settings.milvus_uri)

    if _looks_like_milvus_collection_name(base_id):
        try:
            if utility.has_collection(base_id):
                return base_id
        except Exception:
            # If Milvus rejects the name for any reason, fall through to mapping.
            pass

    base_map = _parse_base_id_map()
    if base_map:
        mapped = base_map.get(base_id)
        if isinstance(mapped, str) and mapped.strip():
            return mapped.strip()
        if isinstance(mapped, dict):
            v = mapped.get("milvus_patch_collection") or mapped.get("milvus_collection")
            if isinstance(v, str) and v.strip():
                return v.strip()

    fallback = (settings.external_milvus_colpali_patch_collection or "").strip()
    if fallback:
        return fallback

    return None


def _extract_dense_query_vecs(data: Any) -> np.ndarray:
    """Normalize query vectors from ChatService input into (nq, dim) float32."""
    dense = None
    if isinstance(data, dict):
        dense = data.get("dense_vecs")
    else:
        dense = data
    if dense is None:
        raise ValueError(
            "Milvus external provider requires dense_vecs or list of vectors"
        )

    arr = np.asarray(dense, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.ndim != 2:
        raise ValueError(f"Expected query vectors with ndim=2, got shape={arr.shape}")
    return arr


@dataclass(frozen=True)
class _PatchHit:
    score: float
    file_id: str
    page_number: int
    image_id: str | None
    filename: str | None


class MilvusColPaliPatchMaxSimVectorSearchProvider(VectorSearchProvider):
    """Two-stage ColPali retrieval against a patch-level Milvus collection.

    Storage assumption:
    - One row = one patch vector.
    - Scalar metadata fields: file_id, page_number, image_id, filename.

    Query assumption:
    - `data` is a multivector query: (nq, dim).

    Algorithm:
    1. Candidate generation: ANN search using the mean query vector, retrieving
       `external_milvus_colpali_candidate_patches` patch hits.
    2. Candidate pages: unique (file_id, page_number) capped to `external_milvus_colpali_max_pages`.
    3. Rerank: For each candidate page, fetch up to `external_milvus_colpali_max_patches_per_page`
       patch vectors and compute MaxSim score = sum_i max_j dot(q_i, d_j).

    This stays "strictly real": no mock scores, no dummy vectors.
    """

    def __init__(
        self,
        vector_field: str | None = None,
        candidate_patches: int | None = None,
        max_pages: int | None = None,
        max_patches_per_page: int | None = None,
    ):
        self._vector_field = (
            vector_field or settings.external_milvus_colpali_vector_field or "vector"
        )
        self._candidate_patches = int(
            candidate_patches
            if candidate_patches is not None
            else settings.external_milvus_colpali_candidate_patches
        )
        self._max_pages = int(
            max_pages
            if max_pages is not None
            else settings.external_milvus_colpali_max_pages
        )
        self._max_patches_per_page = int(
            max_patches_per_page
            if max_patches_per_page is not None
            else settings.external_milvus_colpali_max_patches_per_page
        )

    async def base_exists(self, base_id: str) -> bool:
        from pymilvus import connections, utility

        if not base_id:
            return False
        connections.connect("default", uri=settings.milvus_uri)
        coll = _resolve_milvus_collection_for_base_id(base_id)
        if not coll:
            return False
        return bool(utility.has_collection(coll))

    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[VectorSearchHit]:
        from pymilvus import Collection, connections

        if not base_id:
            return []

        connections.connect("default", uri=settings.milvus_uri)
        effective_collection = _resolve_milvus_collection_for_base_id(base_id)
        if not effective_collection:
            logger.debug(
                f"Milvus external provider: unmapped base_id={base_id!r} (no effective collection)"
            )
            return []

        collection = Collection(effective_collection)
        schema_fields = {f.name for f in collection.schema.fields}

        q = _extract_dense_query_vecs(data)  # (nq, dim)
        q_mean = np.mean(q, axis=0, dtype=np.float32)

        # Some collections (e.g. `*_el`) omit `filename` to save space. Keep this
        # provider compatible with both schemas.
        candidate_output_fields = ["file_id", "page_number", "image_id"]
        if "filename" in schema_fields:
            candidate_output_fields.append("filename")

        # Candidate generation via ANN on the patch vectors.
        # For HNSW, Milvus requires ef >= k (limit). Keep ef reasonably bounded but valid.
        k = max(1, int(self._candidate_patches))
        search_params = {"metric_type": "IP", "params": {"ef": max(128, k)}}
        try:
            search_result = cast(
                list[Any],
                cast(
                    Any,
                    collection.search(
                        data=[q_mean.tolist()],
                        anns_field=self._vector_field,
                        param=search_params,
                        limit=k,
                        output_fields=candidate_output_fields,
                    ),
                ),
            )
        except Exception as e:
            raise RuntimeError(
                f"Milvus ANN search failed for base_id={base_id} collection={effective_collection}: {e}"
            ) from e

        patch_hits: list[_PatchHit] = []
        try:
            hits0 = cast(list[Any], search_result[0])
        except Exception:
            hits0 = []

        for h in hits0:
            try:
                ent = getattr(h, "entity", None)
                if ent is None:
                    continue
                file_id = str(ent.get("file_id") or "")
                page_number = int(ent.get("page_number") or 0)
                # Page numbering may be 0-based in some corpora; do not drop page 0.
                if not file_id or page_number < 0:
                    continue
                patch_hits.append(
                    _PatchHit(
                        score=float(h.score),
                        file_id=file_id,
                        page_number=page_number,
                        image_id=ent.get("image_id"),
                        filename=ent.get("filename"),
                    )
                )
            except Exception:
                continue

        if not patch_hits:
            return []

        # Unique candidate pages.
        seen_pages: set[tuple[str, int]] = set()
        candidate_pages: list[tuple[str, int]] = []
        for h in patch_hits:
            key = (h.file_id, h.page_number)
            if key in seen_pages:
                continue
            seen_pages.add(key)
            candidate_pages.append(key)
            if len(candidate_pages) >= self._max_pages:
                break

        # Fetch patches per candidate page and compute exact MaxSim.
        loop = asyncio.get_running_loop()

        async def score_page(
            file_id: str, page_number: int
        ) -> tuple[float, str, int, str | None, str | None]:
            expr = f"file_id == {_json_quote(file_id)} && page_number == {int(page_number)}"

            def _query() -> list[dict[str, Any]]:
                output_fields = [
                    self._vector_field,
                    "file_id",
                    "page_number",
                    "image_id",
                ]
                if "filename" in schema_fields:
                    output_fields.append("filename")
                return cast(
                    list[dict[str, Any]],
                    collection.query(
                        expr=expr,
                        output_fields=output_fields,
                        limit=self._max_patches_per_page,
                    ),
                )

            rows = cast(
                list[dict[str, Any]],
                await loop.run_in_executor(None, _query),
            )
            vecs: list[list[float]] = []
            image_id = None
            filename = None
            for row in rows or []:
                v = row.get(self._vector_field)
                if isinstance(v, list) and v:
                    vecs.append(v)
                if image_id is None:
                    image_id = row.get("image_id")
                if filename is None:
                    filename = row.get("filename")
                if len(vecs) >= self._max_patches_per_page:
                    break

            if not vecs:
                return (float("-inf"), file_id, int(page_number), image_id, filename)

            d = np.asarray(vecs, dtype=np.float32)  # (nd, dim)
            sim = q @ d.T  # (nq, nd)
            score = float(np.max(sim, axis=1).sum())
            return (score, file_id, int(page_number), image_id, filename)

        tasks = [score_page(fid, pn) for fid, pn in candidate_pages]
        scored_pages_raw = await asyncio.gather(*tasks, return_exceptions=True)
        scored_pages = cast(
            list[tuple[float, str, int, str | None, str | None] | BaseException],
            scored_pages_raw,
        )

        scored_ok: list[tuple[float, str, int, str | None, str | None]] = []
        for item in scored_pages:
            if isinstance(item, BaseException):
                logger.debug(f"MaxSim scoring failed for a candidate page: {item}")
                continue
            scored_ok.append(item)

        scored_ok.sort(key=lambda x: x[0], reverse=True)
        k = max(0, int(top_k))
        if k:
            scored_ok = scored_ok[:k]

        hits: list[VectorSearchHit] = []
        for score, file_id, page_number, image_id, filename in scored_ok:
            if score == float("-inf"):
                continue
            hits.append(
                {
                    "score": score,
                    "base_id": str(base_id),
                    "file_id": file_id,
                    "page_number": int(page_number),
                    "image_id": image_id,
                    "filename": filename or file_id,
                }
            )
        return hits


class MilvusPagesSparseMetadataProvider(MetadataProvider):
    """Metadata provider reading page previews from a Milvus pages_sparse collection.

    This is a pragmatic adapter for cases where you already computed:
    - page-level sparse vectors
    - a `text_preview` field per page

    It does not require Mongo/MinIO.
    """

    def __init__(self, collection_name: str | None = None):
        self._collection_name = (
            collection_name or settings.external_milvus_pages_sparse_collection or ""
        ).strip()

    async def get_page_previews(
        self, refs: list[tuple[str, str, int]]
    ) -> dict[tuple[str, int], str]:
        from pymilvus import Collection, connections, utility

        if not self._collection_name:
            return {}

        connections.connect("default", uri=settings.milvus_uri)
        if not utility.has_collection(self._collection_name):
            return {}

        coll = Collection(self._collection_name)
        loop = asyncio.get_running_loop()

        # Batch by file_id to reduce query count.
        by_file: dict[str, set[int]] = {}
        for _base_id, file_id, page_number in refs:
            # Do not drop page 0: allow 0-based page numbering.
            if not file_id or page_number is None:
                continue
            try:
                pn = int(page_number)
            except Exception:
                continue
            by_file.setdefault(str(file_id), set()).add(pn)

        previews: dict[tuple[str, int], str] = {}

        def _query_file(file_id: str, pages: list[int]) -> list[dict[str, Any]]:
            expr = f"file_id == {_json_quote(file_id)} && page_number in {pages}"
            return cast(
                list[dict[str, Any]],
                coll.query(
                    expr=expr,
                    output_fields=["file_id", "page_number", "text_preview"],
                    limit=len(pages),
                ),
            )

        for file_id, pages_set in by_file.items():
            pages = sorted(pages_set)
            try:
                rows = cast(
                    list[dict[str, Any]],
                    await loop.run_in_executor(
                        None, lambda: _query_file(file_id, pages)
                    ),
                )
            except Exception as e:
                logger.debug(f"pages_sparse query failed for file_id={file_id}: {e}")
                continue
            for row in rows or []:
                try:
                    fid = str(row.get("file_id") or "")
                    pn = int(row.get("page_number") or 0)
                    text = str(row.get("text_preview") or "")
                    if fid and pn >= 0:
                        previews[(fid, pn)] = text
                except Exception:
                    continue

        return previews

    async def get_hit_asset_info(
        self, hits: list[VectorSearchHit]
    ) -> list[HitAssetInfo]:
        # We don't know your asset mapping yet; return errors so ChatService injects
        # fallback text previews (still real) without attempting images.
        infos: list[HitAssetInfo] = []
        for h in hits:
            infos.append(
                {
                    "status": "error",
                    "message": "external_assets_unconfigured",
                    "knowledge_db_id": str(h.get("base_id") or ""),
                    "file_id": str(h.get("file_id") or ""),
                    "page_number": int(h.get("page_number") or 0),
                    "image_id": h.get("image_id"),
                }
            )
        return infos
