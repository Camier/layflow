"""Default retrieval providers backed by the Layra stack (Milvus/Mongo/MinIO)."""

from __future__ import annotations

import asyncio
import time
from functools import partial
from typing import Any

from app.core.logging import logger
from app.core.rag.providers import (
    EmbeddingProvider,
    HitAssetInfo,
    MetadataProvider,
    VectorSearchHit,
    VectorSearchProvider,
)
from app.common.ids import to_milvus_collection_name


class _PagePreviewCache:
    def __init__(self, maxsize: int = 500, ttl: int = 300):
        self._cache: dict[tuple[str, str, int], tuple[str, float]] = {}
        self._maxsize = maxsize
        self._ttl = ttl

    def get(self, base_id: str, file_id: str, page_number: int) -> str | None:
        key = (base_id, file_id, page_number)
        entry = self._cache.get(key)
        if entry is None:
            return None
        value, timestamp = entry
        if time.time() - timestamp > self._ttl:
            del self._cache[key]
            return None
        return value

    def set(self, base_id: str, file_id: str, page_number: int, value: str) -> None:
        if len(self._cache) >= self._maxsize:
            oldest_key = next(iter(self._cache))
            del self._cache[oldest_key]
        self._cache[(base_id, file_id, page_number)] = (value, time.time())


_page_preview_cache = _PagePreviewCache()


class HttpxEmbeddingProvider(EmbeddingProvider):
    async def embed_dense_text(self, texts: list[str]) -> Any:
        # Local import: keeps service coupling out of import-time paths.
        from app.retrieval.get_embedding import get_embeddings_from_httpx

        return await get_embeddings_from_httpx(texts, endpoint="embed_text")

    async def embed_sparse_text(self, texts: list[str]) -> Any:
        from app.retrieval.get_embedding import get_sparse_embeddings

        return await get_sparse_embeddings(texts)


class MilvusVectorSearchProvider(VectorSearchProvider):
    async def base_exists(self, base_id: str) -> bool:
        from app.db.vector_db import vector_db_client

        collection_name = to_milvus_collection_name(base_id)
        loop = asyncio.get_running_loop()
        try:
            return bool(
                await loop.run_in_executor(
                    None, partial(vector_db_client.check_collection, collection_name)
                )
            )
        except Exception:
            return False

    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[VectorSearchHit]:
        from app.db.vector_db import vector_db_client

        collection_name = to_milvus_collection_name(base_id)
        loop = asyncio.get_running_loop()
        scores: list[dict[str, Any]] = await loop.run_in_executor(
            None,
            partial(vector_db_client.search, collection_name, data=data, topk=top_k),
        )

        # Normalize hit shape, keeping provider-specific keys if present.
        hits: list[VectorSearchHit] = []
        for score in scores or []:
            try:
                score = dict(score)
            except Exception:
                continue
            score.setdefault("base_id", str(base_id))
            hits.append(score)  # type: ignore[arg-type]
        return hits


class LayraStackMetadataProvider(MetadataProvider):
    async def get_page_previews(
        self, refs: list[tuple[str, str, int]]
    ) -> dict[tuple[str, int], str]:
        from app.db.vector_db import vector_db_client

        previews: dict[tuple[str, int], str] = {}
        pairs_by_collection: dict[str, list[tuple[str, int]]] = {}
        uncached_refs: list[tuple[str, str, int]] = []

        for base_id, file_id, page_number in refs:
            if not base_id or not file_id or not page_number:
                continue
            cached = _page_preview_cache.get(base_id, str(file_id), int(page_number))
            if cached is not None:
                previews[(str(file_id), int(page_number))] = cached
            else:
                uncached_refs.append((base_id, file_id, page_number))
                collection_name = to_milvus_collection_name(base_id)
                pairs_by_collection.setdefault(collection_name, []).append(
                    (str(file_id), int(page_number))
                )

        for collection_name, pairs in pairs_by_collection.items():
            try:
                coll_previews = vector_db_client.get_page_previews(
                    collection_name, pairs
                )
            except Exception:
                coll_previews = None
            if not coll_previews:
                continue
            for (file_id, page_number), text in coll_previews.items():
                try:
                    text_str = str(text or "")
                    previews[(str(file_id), int(page_number))] = text_str
                    for base_id, _, _ in uncached_refs:
                        _page_preview_cache.set(
                            base_id, str(file_id), int(page_number), text_str
                        )
                        break
                except Exception:
                    continue

        return previews

    async def get_hit_asset_info(
        self, hits: list[VectorSearchHit]
    ) -> list[HitAssetInfo]:
        # We intentionally allow Mongo to be absent in headless mode.
        try:
            from app.db.repositories.repository_manager import get_repository_manager

            repo_manager = await get_repository_manager()
        except Exception:
            logger.debug("Mongo unavailable for hit metadata; returning error infos")
            return [
                {
                    "status": "error",
                    "message": "mongo_unavailable",
                    "file_id": str(h.get("file_id") or ""),
                    "page_number": int(h.get("page_number") or 0),
                    "image_id": h.get("image_id"),
                    "knowledge_db_id": str(h.get("base_id") or ""),
                }
                for h in hits
            ]

        file_image_pairs = [(h.get("file_id"), h.get("image_id")) for h in hits]
        raw_infos = await repo_manager.file.get_files_and_images_batch(file_image_pairs)

        infos: list[HitAssetInfo] = []
        for hit, raw in zip(hits, raw_infos):
            if not isinstance(raw, dict) or raw.get("status") != "success":
                message = "metadata_error"
                if isinstance(raw, dict):
                    message = str(raw.get("message") or message)
                infos.append(
                    {
                        "status": "error",
                        "message": message,
                        "file_id": str(hit.get("file_id") or ""),
                        "page_number": int(hit.get("page_number") or 0),
                        "image_id": hit.get("image_id"),
                        "knowledge_db_id": str(hit.get("base_id") or ""),
                    }
                )
                continue

            infos.append(
                {
                    "status": "success",
                    "knowledge_db_id": str(
                        raw.get("knowledge_db_id") or hit.get("base_id") or ""
                    ),
                    "file_name": str(
                        raw.get("file_name")
                        or hit.get("filename")
                        or hit.get("file_id")
                        or ""
                    ),
                    "file_id": str(hit.get("file_id") or ""),
                    "page_number": int(hit.get("page_number") or 0),
                    "image_id": hit.get("image_id"),
                    "file_url": str(raw.get("file_minio_url") or ""),
                    "image_url": str(raw.get("image_minio_url") or ""),
                    "image_ref": raw.get("image_minio_filename"),
                }
            )

        return infos
