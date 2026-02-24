"""External-store retrieval providers (filesystem-first).

These providers are designed to work with precomputed assets owned outside Layra:
- structured extractions (page previews, metadata) as JSONL
- per-page ColPali/ColQwen patch embeddings as NPZ (or similar) + a JSONL manifest
- rendered page images on disk

They do not require Mongo, Milvus, or MinIO.

IMPORTANT:
- No datasets or paths are hardcoded. Everything is configured via env/settings.
- This implementation is intentionally simple (brute force). For large corpora,
  you likely want to back this with a proper ANN/vector DB and implement a
  VectorSearchProvider for that store.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.core.logging import logger
from app.core.rag.providers import (
    AssetProvider,
    HitAssetInfo,
    MetadataProvider,
    VectorSearchHit,
    VectorSearchProvider,
)


def _is_http_url(value: str) -> bool:
    v = value.lower()
    return v.startswith("http://") or v.startswith("https://")


class FilesystemAssetProvider(AssetProvider):
    """Resolve image_ref from filesystem paths or HTTP(S) URLs."""

    async def image_ref_to_base64(self, image_ref: Any) -> str | None:
        if not image_ref:
            return None

        # Pass-through: if already a structured image_url dict exists, caller should skip.
        if isinstance(image_ref, dict):
            return None

        if not isinstance(image_ref, str):
            return None

        if _is_http_url(image_ref):
            # Local import to keep http stack optional.
            import httpx

            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(image_ref)
                resp.raise_for_status()
                return base64.b64encode(resp.content).decode("ascii")

        path = Path(image_ref)
        if not path.exists() or not path.is_file():
            logger.debug(f"FilesystemAssetProvider: image not found: {image_ref}")
            return None

        data = path.read_bytes()
        return base64.b64encode(data).decode("ascii")


@dataclass(frozen=True)
class _VectorManifestRow:
    base_id: str
    file_id: str
    page_number: int
    npz_path: str
    image_id: str | None = None
    filename: str | None = None


class LocalNpzVectorSearchProvider(VectorSearchProvider):
    """Vector search against local NPZ patch embeddings (brute force MaxSim).

    Expected manifest format (JSONL), one record per page:
    - base_id: str
    - file_id: str
    - page_number: int
    - npz_path: str (absolute or relative to EXTERNAL_ASSETS_ROOT)
    - image_id: optional str
    - filename: optional str

    Expected NPZ content:
    - array key: "vecs" (preferred) or "colqwen_vecs" or "colpali_vecs"
    - shape: (num_patches, dim), dtype float32/float16/float64
    """

    def __init__(
        self,
        manifest_jsonl: str,
        assets_root: str = "",
        cache_size: int = 128,
    ):
        self._manifest_jsonl = manifest_jsonl
        self._assets_root = assets_root
        self._rows_by_base: dict[str, list[_VectorManifestRow]] = {}
        self._loaded = False
        self._load_lock = asyncio.Lock()
        self._cache_size = max(0, int(cache_size))
        self._vec_cache: dict[str, np.ndarray] = {}
        self._cache_fifo: list[str] = []

    async def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        async with self._load_lock:
            if self._loaded:
                return
            if not self._manifest_jsonl:
                raise ValueError(
                    "external_vectors_manifest_jsonl is required when using LocalNpzVectorSearchProvider"
                )
            path = Path(self._manifest_jsonl)
            if not path.exists():
                raise FileNotFoundError(
                    f"Vector manifest JSONL not found: {self._manifest_jsonl}"
                )

            rows_by_base: dict[str, list[_VectorManifestRow]] = {}
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    base_id = str(rec.get("base_id") or rec.get("baseId") or "")
                    file_id = str(rec.get("file_id") or rec.get("fileId") or "")
                    page_number = rec.get("page_number") or rec.get("pageNumber")
                    npz_path = str(rec.get("npz_path") or rec.get("vectors_path") or "")
                    if not base_id or not file_id or not page_number or not npz_path:
                        continue
                    try:
                        pn = int(page_number)
                    except Exception:
                        continue
                    row = _VectorManifestRow(
                        base_id=base_id,
                        file_id=file_id,
                        page_number=pn,
                        npz_path=npz_path,
                        image_id=rec.get("image_id") or rec.get("imageId"),
                        filename=rec.get("filename") or rec.get("file_name"),
                    )
                    rows_by_base.setdefault(base_id, []).append(row)

            self._rows_by_base = rows_by_base
            self._loaded = True

    async def base_exists(self, base_id: str) -> bool:
        await self._ensure_loaded()
        return bool(self._rows_by_base.get(base_id))

    def _resolve_npz_path(self, npz_path: str) -> str:
        if os.path.isabs(npz_path):
            return npz_path
        if self._assets_root:
            return str(Path(self._assets_root) / npz_path)
        return npz_path

    def _load_doc_vecs(self, npz_path: str) -> np.ndarray:
        resolved = self._resolve_npz_path(npz_path)
        cached = self._vec_cache.get(resolved)
        if cached is not None:
            return cached

        data = np.load(resolved, allow_pickle=False)
        vecs = None
        for key in ["vecs", "colqwen_vecs", "colpali_vecs"]:
            if key in data:
                vecs = data[key]
                break
        if vecs is None:
            raise ValueError(f"NPZ missing expected vector array key: {resolved}")

        vecs = np.asarray(vecs, dtype=np.float32)

        if self._cache_size > 0:
            self._vec_cache[resolved] = vecs
            self._cache_fifo.append(resolved)
            if len(self._cache_fifo) > self._cache_size:
                evict = self._cache_fifo.pop(0)
                self._vec_cache.pop(evict, None)

        return vecs

    def _extract_dense_query_vecs(self, data: Any) -> np.ndarray | None:
        dense_vecs = None
        if isinstance(data, dict):
            dense_vecs = data.get("dense_vecs")
        else:
            dense_vecs = data

        if dense_vecs is None:
            return None

        try:
            arr = np.asarray(dense_vecs, dtype=np.float32)
        except Exception:
            return None

        if arr.ndim == 1:
            # Single vector
            arr = arr.reshape(1, -1)
        if arr.ndim != 2:
            return None
        return arr

    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[VectorSearchHit]:
        await self._ensure_loaded()

        q = self._extract_dense_query_vecs(data)
        if q is None:
            raise ValueError(
                "LocalNpzVectorSearchProvider requires dense query vectors"
            )

        rows = self._rows_by_base.get(base_id) or []
        if not rows:
            return []

        # Brute force MaxSim: sum_i max_j dot(q_i, d_j)
        scored: list[tuple[float, _VectorManifestRow]] = []
        for row in rows:
            try:
                d = self._load_doc_vecs(row.npz_path)
                sim = q @ d.T  # (nq, nd)
                score = float(np.max(sim, axis=1).sum())
                scored.append((score, row))
            except Exception as e:
                logger.debug(
                    f"LocalNpzVectorSearchProvider: failed doc vecs for {row.npz_path}: {e}"
                )
                continue

        scored.sort(key=lambda x: x[0], reverse=True)
        k = max(0, int(top_k))
        if k:
            scored = scored[:k]

        hits: list[VectorSearchHit] = []
        for score, row in scored:
            hits.append(
                {
                    "score": score,
                    "base_id": base_id,
                    "file_id": row.file_id,
                    "page_number": row.page_number,
                    "image_id": row.image_id,
                    "filename": row.filename or row.file_id,
                }
            )
        return hits


class JsonlExtractionMetadataProvider(MetadataProvider):
    """Metadata provider backed by a JSONL extraction store."""

    def __init__(self, extractions_jsonl: str, assets_root: str = ""):
        self._extractions_jsonl = extractions_jsonl
        self._assets_root = assets_root
        self._loaded = False
        self._load_lock = asyncio.Lock()
        self._page_map: dict[tuple[str, int], dict[str, Any]] = {}

    def _resolve_path(self, maybe_path: str) -> str:
        if not maybe_path:
            return ""
        if os.path.isabs(maybe_path):
            return maybe_path
        if self._assets_root:
            return str(Path(self._assets_root) / maybe_path)
        return maybe_path

    async def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        async with self._load_lock:
            if self._loaded:
                return
            if not self._extractions_jsonl:
                raise ValueError(
                    "external_extractions_jsonl is required when using JsonlExtractionMetadataProvider"
                )
            path = Path(self._extractions_jsonl)
            if not path.exists():
                raise FileNotFoundError(
                    f"Extractions JSONL not found: {self._extractions_jsonl}"
                )

            page_map: dict[tuple[str, int], dict[str, Any]] = {}
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    file_id = str(rec.get("file_id") or rec.get("fileId") or "")
                    page_number = rec.get("page_number") or rec.get("pageNumber")
                    if not file_id or page_number is None:
                        continue
                    try:
                        pn = int(page_number)
                    except Exception:
                        continue
                    page_map[(file_id, pn)] = rec

            self._page_map = page_map
            self._loaded = True

    async def get_page_previews(
        self, refs: list[tuple[str, str, int]]
    ) -> dict[tuple[str, int], str]:
        await self._ensure_loaded()
        previews: dict[tuple[str, int], str] = {}
        for _base_id, file_id, page_number in refs:
            rec = self._page_map.get((str(file_id), int(page_number)))
            if not rec:
                continue
            preview = rec.get("text_preview") or rec.get("preview") or rec.get("text")
            if preview:
                previews[(str(file_id), int(page_number))] = str(preview)
        return previews

    async def get_hit_asset_info(
        self, hits: list[VectorSearchHit]
    ) -> list[HitAssetInfo]:
        await self._ensure_loaded()

        infos: list[HitAssetInfo] = []
        for h in hits:
            fid = str(h.get("file_id") or "")
            pn = int(h.get("page_number") or 0)
            base_id = str(h.get("base_id") or "")
            rec = self._page_map.get((fid, pn))
            if not rec:
                infos.append(
                    {
                        "status": "error",
                        "message": "extraction_not_found",
                        "knowledge_db_id": base_id,
                        "file_id": fid,
                        "page_number": pn,
                        "image_id": h.get("image_id"),
                    }
                )
                continue

            file_name = str(
                rec.get("file_name") or rec.get("filename") or h.get("filename") or fid
            )
            pdf_path = self._resolve_path(
                str(rec.get("pdf_path") or rec.get("pdf") or "")
            )
            image_path = self._resolve_path(
                str(rec.get("image_path") or rec.get("page_image_path") or "")
            )

            infos.append(
                {
                    "status": "success",
                    "knowledge_db_id": base_id,
                    "file_name": file_name,
                    "file_id": fid,
                    "page_number": pn,
                    "image_id": h.get("image_id"),
                    "file_url": pdf_path,
                    "image_url": image_path,
                    "image_ref": image_path,
                }
            )

        return infos
