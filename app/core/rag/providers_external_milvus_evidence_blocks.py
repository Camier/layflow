"""Milvus-backed block-level evidence retrieval (EmbeddingList/MAX_SIM).

This provider searches the *block* EmbeddingList collection built from DataLab layout blocks:
- Collection default: `colpali_kanna_128_evidence_blocks_el`
- Field: `patches[vector]` (ARRAY<STRUCT{vector: float[128]}>)
- Metric: MAX_SIM_IP or MAX_SIM_COSINE

This is intentionally separate from page-level patch collections (`colpali_kanna_128`, `*_el`),
because the schema and usage are different: we care about stable block anchors for citation-grade writing.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Sequence

from app.core.config import settings
from app.core.logging import logger
from app.core.rag.providers import EvidenceBlockHit, EvidenceBlocksProvider


def _json_quote(value: str) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _milvus_in_filter(field_name: str, values: Sequence[str]) -> str:
    vals = [str(v).strip() for v in values if str(v).strip()]
    if not vals:
        return "false"
    return f"{field_name} in [{', '.join(_json_quote(v) for v in vals)}]"


def _milvus_in_int_filter(field_name: str, values: Sequence[int]) -> str:
    out: list[int] = []
    for v in values:
        try:
            out.append(int(v))
        except Exception:
            continue
    if not out:
        return "false"
    out = sorted(set(out))
    return f"{field_name} in [{', '.join(str(v) for v in out)}]"


class MilvusEvidenceBlocksEmbeddingListProvider(EvidenceBlocksProvider):
    """Search a block-level EmbeddingList collection (MAX_SIM) with mandatory prefiltering."""

    def __init__(
        self,
        *,
        collection_name: str | None = None,
        metric_type: str | None = None,
        prefilter_level: str | None = None,
    ) -> None:
        self._collection_name = (
            collection_name
            or getattr(settings, "rag_evidence_blocks_collection", "")
            or "colpali_kanna_128_evidence_blocks_el"
        ).strip()
        self._metric_type = (
            metric_type
            or getattr(settings, "rag_evidence_blocks_metric", "")
            or "MAX_SIM_IP"
        ).strip()
        self._prefilter_level = (
            prefilter_level
            or getattr(settings, "rag_evidence_blocks_prefilter_level", "")
            or "doc"
        ).strip()

    async def search(
        self,
        *,
        query: str,  # noqa: ARG002 - kept for interface parity / logging
        dense_vecs: Any,
        candidate_file_ids: list[str],
        candidate_pages: list[tuple[str, int]] | None,
        top_k: int,
    ) -> list[EvidenceBlockHit]:
        # Safety: do not allow global MAX_SIM over the whole block corpus in runtime.
        # It is expensive and can fail depending on Milvus build/resources.
        file_ids = [
            str(x).strip() for x in (candidate_file_ids or []) if str(x).strip()
        ]

        # Normalize dense_vecs into a plain list-of-vectors.
        q = dense_vecs
        if isinstance(dense_vecs, dict):
            q = dense_vecs.get("dense_vecs") or dense_vecs.get("data") or []
        if not isinstance(q, list) or not q:
            return []

        # Candidate pages are optional; if present and configured, they further narrow compute.
        pages_by_file: dict[str, set[int]] = {}
        if candidate_pages:
            for fid, pn in candidate_pages:
                fid2 = str(fid).strip()
                if not fid2:
                    continue
                try:
                    pn2 = int(pn)
                except Exception:
                    continue
                pages_by_file.setdefault(fid2, set()).add(pn2)

        # Allow page-only candidates: infer file_ids from candidate_pages.
        if not file_ids and pages_by_file:
            file_ids = sorted(pages_by_file.keys())
        if not file_ids:
            return []

        if str(self._prefilter_level).lower() == "page" and pages_by_file:
            parts: list[str] = []
            for fid in file_ids:
                pns = sorted(pages_by_file.get(fid) or set())
                if not pns:
                    parts.append(f"(file_id == {_json_quote(fid)})")
                else:
                    parts.append(
                        f"(file_id == {_json_quote(fid)} && {_milvus_in_int_filter('page_number', pns)})"
                    )
            filt = "(" + " || ".join(parts) + ")"
        else:
            filt = "(" + _milvus_in_filter("file_id", file_ids) + ")"

        limit = max(0, int(top_k))
        if limit <= 0:
            return []

        loop = asyncio.get_running_loop()

        def _do_search() -> list[dict[str, Any]]:
            try:
                from pymilvus.client.embedding_list import EmbeddingList
                from pymilvus import MilvusClient
            except Exception as exc:  # pragma: no cover
                raise RuntimeError(
                    "pymilvus>=2.6.0 is required for EmbeddingList evidence blocks"
                ) from exc

            client = MilvusClient(uri=str(settings.milvus_uri))
            if not self._collection_name or not client.has_collection(
                str(self._collection_name)
            ):
                return []

            el = EmbeddingList(q)
            kwargs: dict[str, Any] = dict(
                collection_name=str(self._collection_name),
                data=[el],
                anns_field="patches[vector]",
                limit=limit,
                filter=str(filt),
                output_fields=[
                    "file_id",
                    "doc_id",
                    "doc_dirname",
                    "page_number",
                    "block_id",
                    "block_type",
                    "bbox_x0",
                    "bbox_y0",
                    "bbox_x1",
                    "bbox_y1",
                    "has_image",
                    "image_filename",
                    "image_sha256",
                    "text_preview",
                    "html_preview",
                ],
                search_params={
                    "metric_type": str(self._metric_type),
                    "params": {"ef": 128},
                },
            )

            try:
                res = client.search(**kwargs)
            except TypeError:
                # Some client versions don't accept 'filter' kwarg on search().
                kwargs.pop("filter", None)
                res = client.search(**kwargs)

            hits = (res[0] if res else []) or []
            out: list[dict[str, Any]] = []
            for h in hits:
                entity = h.get("entity") or {}
                out.append(
                    {
                        "score": h.get("distance", h.get("score", 0.0)),
                        "file_id": entity.get("file_id"),
                        "page_number": entity.get("page_number"),
                        "block_id": entity.get("block_id"),
                        "block_type": entity.get("block_type"),
                        "doc_id": entity.get("doc_id"),
                        "doc_dirname": entity.get("doc_dirname"),
                        "bbox": [
                            entity.get("bbox_x0"),
                            entity.get("bbox_y0"),
                            entity.get("bbox_x1"),
                            entity.get("bbox_y1"),
                        ],
                        "has_image": entity.get("has_image"),
                        "image_filename": entity.get("image_filename"),
                        "image_sha256": entity.get("image_sha256"),
                        "text_preview": entity.get("text_preview"),
                        "html_preview": entity.get("html_preview"),
                    }
                )
            return out

        try:
            rows = await loop.run_in_executor(None, _do_search)
        except Exception as e:
            logger.debug(f"Evidence blocks search failed (non-fatal): {e}")
            return []

        # Final normalization: ensure types are predictable for downstream ledger code.
        hits_out: list[EvidenceBlockHit] = []
        for r in rows or []:
            try:
                file_id = str(r.get("file_id") or "").strip()
                if not file_id:
                    continue
                pn = int(r.get("page_number") or 0)
                bid = str(r.get("block_id") or "").strip()
                btype = str(r.get("block_type") or "").strip()
                if not bid or not btype:
                    continue
                bbox = r.get("bbox") or [0.0, 0.0, 0.0, 0.0]
                if not isinstance(bbox, list) or len(bbox) != 4:
                    bbox = [0.0, 0.0, 0.0, 0.0]
                hits_out.append(
                    {
                        "score": float(r.get("score") or 0.0),
                        "file_id": file_id,
                        "doc_id": str(r.get("doc_id") or ""),
                        "doc_dirname": str(r.get("doc_dirname") or ""),
                        "page_number": pn,
                        "block_id": bid,
                        "block_type": btype,
                        "bbox": [float(x or 0.0) for x in bbox],
                        "has_image": bool(r.get("has_image") or False),
                        "image_filename": str(r.get("image_filename") or ""),
                        "image_sha256": str(r.get("image_sha256") or ""),
                        "text_preview": str(r.get("text_preview") or ""),
                        "html_preview": str(r.get("html_preview") or ""),
                    }
                )
            except Exception:
                continue

        return hits_out
