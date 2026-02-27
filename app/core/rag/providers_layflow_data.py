"""Metadata provider backed by layflow's local `data/` directory.

This provider is intended for the "external stores" mode where:
- PDFs live on disk (data/pdfs/*.pdf)
- structured extractions live on disk (data/extractions/*)
- chunk text is available as JSONL (per-doc rag/chunks.jsonl)
- extracted figures/images live under extraction `_assets/<doc_id>/...`

It deliberately does not depend on Mongo or MinIO.

NOTE:
- This provider focuses on making workflows runnable headlessly with real data.
- It does not try to perfectly match Layra's original MinIO URL scheme.
"""

from __future__ import annotations

import asyncio
import html as html_lib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings
from app.core.logging import logger
from app.core.rag.providers import HitAssetInfo, MetadataProvider, VectorSearchHit


_TAG_RE = re.compile(r"<[^>]+>")


def _html_to_text(value: str) -> str:
    # Cheap and cheerful; we only need stable previews, not full fidelity HTML rendering.
    if not value:
        return ""
    v = value.replace("<br/>", " ").replace("<br>", " ").replace("</p>", "\n")
    v = _TAG_RE.sub("", v)
    v = html_lib.unescape(v)
    v = re.sub(r"[ \t]+", " ", v)
    v = re.sub(r"\n{3,}", "\n\n", v)
    return v.strip()


@dataclass(frozen=True)
class _IdMapRow:
    file_id: str
    filename: str
    doc_id: str


class LayflowDataDirMetadataProvider(MetadataProvider):
    """MetadataProvider that reads from the local layflow data directory."""

    def __init__(
        self,
        data_root: str | None = None,
        *,
        preview_char_limit: int = 1200,
        max_blocks_per_page: int = 40,
    ):
        # Resolve a stable default independent of current working directory:
        #   <repo>/backend/app/core/rag/providers_layflow_data.py
        # -> backend_dir = parents[3]
        backend_dir = Path(__file__).resolve().parents[3]
        default_data_dir = backend_dir / "data"

        # If EXTERNAL_DATA_ROOT is unset, we fall back to EXTERNAL_ASSETS_ROOT (historic name),
        # then to the backend-local data directory.
        root_str = (
            (data_root or "").strip()
            or (getattr(settings, "external_data_root", "") or "").strip()
            or (settings.external_assets_root or "").strip()
        )

        if root_str:
            root_path = Path(root_str)
            # If the user provides a relative path but executes from backend/, help them:
            # try interpreting the path relative to backend_dir as a fallback.
            if not root_path.is_absolute() and not root_path.exists():
                candidate = backend_dir / root_path
                if candidate.exists():
                    root_path = candidate
        else:
            root_path = default_data_dir

        self._data_root = root_path
        self._preview_char_limit = max(200, int(preview_char_limit))
        self._max_blocks_per_page = max(5, int(max_blocks_per_page))

        self._loaded = False
        self._load_lock = asyncio.Lock()
        self._file_id_to_row: dict[str, _IdMapRow] = {}
        self._doc_id_to_extraction_dir: dict[str, Path] = {}

        # Small in-memory cache: (doc_id, page) -> preview text
        self._preview_cache: dict[tuple[str, int], str] = {}

    def _pdf_path_for_filename(self, filename: str) -> Path:
        return self._data_root / "pdfs" / filename

    def _iter_extraction_dirs(self) -> list[Path]:
        candidate_roots: list[Path] = [self._data_root / "extractions"]

        datalab_root_str = (
            getattr(settings, "rag_evidence_blocks_datalab_root", "") or ""
        ).strip()
        if datalab_root_str:
            datalab_root = Path(datalab_root_str)
            if datalab_root.exists() and datalab_root not in candidate_roots:
                candidate_roots.append(datalab_root)

        dirs: list[Path] = []
        seen: set[Path] = set()
        for base in candidate_roots:
            if not base.exists():
                continue
            for p in base.iterdir():
                if not p.is_dir() or p in seen:
                    continue
                seen.add(p)
                if (p / "rag").is_dir() and (
                    (p / "raw").is_dir() or (p / "extracted").is_dir()
                ):
                    dirs.append(p)
        return dirs

    def _read_doc_id_for_extraction_dir(self, d: Path) -> str:
        # raw/doc_id.txt is a stable source if present.
        doc_id_txt = d / "raw" / "doc_id.txt"
        if doc_id_txt.exists():
            try:
                return doc_id_txt.read_text(encoding="utf-8").strip()
            except Exception:
                pass

        norm = d / "normalized.json"
        if norm.exists():
            try:
                rec = json.loads(norm.read_text(encoding="utf-8"))
                v = rec.get("doc_id")
                if isinstance(v, str) and v:
                    return v.strip()
            except Exception:
                pass

        # As a last resort, try extracted/extraction.json (if it has doc_id)
        extracted = d / "extracted" / "extraction.json"
        if extracted.exists():
            try:
                rec = json.loads(extracted.read_text(encoding="utf-8"))
                v = rec.get("doc_id") or rec.get("document_id")
                if isinstance(v, str) and v:
                    return v.strip()
            except Exception:
                pass

        return ""

    async def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        async with self._load_lock:
            if self._loaded:
                return

            if not self._data_root.exists():
                raise FileNotFoundError(
                    f"Layflow data root not found: {self._data_root}"
                )

            id_map_path = self._data_root / "id_mapping.json"
            if not id_map_path.exists():
                raise FileNotFoundError(
                    f"id_mapping.json not found under data root: {id_map_path}"
                )

            try:
                raw = json.loads(id_map_path.read_text(encoding="utf-8"))
            except Exception as e:
                raise ValueError(f"Failed to parse id_mapping.json: {e}") from e

            file_id_to_row: dict[str, _IdMapRow] = {}
            if isinstance(raw, list):
                for item in raw:
                    if not isinstance(item, dict):
                        continue
                    file_id = str(item.get("file_id") or "").strip()
                    filename = str(item.get("filename") or "").strip()
                    doc_id = str(item.get("doc_id") or "").strip()
                    if not file_id or not filename or not doc_id:
                        continue
                    file_id_to_row[file_id] = _IdMapRow(
                        file_id=file_id, filename=filename, doc_id=doc_id
                    )
            else:
                logger.debug(
                    "id_mapping.json unexpected format (expected list[dict]); continuing with empty mapping"
                )

            doc_id_to_extraction_dir: dict[str, Path] = {}
            for d in self._iter_extraction_dirs():
                doc_id = self._read_doc_id_for_extraction_dir(d)
                if not doc_id:
                    continue
                doc_id_to_extraction_dir.setdefault(doc_id, d)

            self._file_id_to_row = file_id_to_row
            self._doc_id_to_extraction_dir = doc_id_to_extraction_dir
            self._loaded = True

            logger.info(
                "LayflowDataDirMetadataProvider loaded "
                f"data_root={self._data_root} "
                f"file_ids={len(self._file_id_to_row)} "
                f"extractions={len(self._doc_id_to_extraction_dir)}"
            )

    def _get_extraction_dir_for_doc(self, doc_id: str) -> Path | None:
        return self._doc_id_to_extraction_dir.get(doc_id)

    def _build_page_preview_from_chunks_jsonl(
        self, chunks_jsonl: Path, page_number: int
    ) -> str:
        if not chunks_jsonl.exists():
            return ""

        out: list[str] = []
        blocks = 0
        try:
            with chunks_jsonl.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    try:
                        pn = int(rec.get("page"))
                    except Exception:
                        continue
                    if pn != int(page_number):
                        continue
                    block_type = str(rec.get("block_type") or "")
                    if block_type not in {
                        "Text",
                        "SectionHeader",
                        "Caption",
                        "ListItem",
                    }:
                        continue
                    html = str(rec.get("html") or "")
                    text = _html_to_text(html)
                    if not text:
                        continue
                    out.append(text)
                    blocks += 1
                    if blocks >= self._max_blocks_per_page:
                        break
                    if sum(len(x) for x in out) >= self._preview_char_limit:
                        break
        except Exception as e:
            logger.debug(f"Failed to read chunks jsonl preview: {chunks_jsonl} ({e})")
            return ""

        joined = "\n".join(out).strip()
        if len(joined) > self._preview_char_limit:
            joined = joined[: self._preview_char_limit]
        return joined

    async def get_page_previews(
        self, refs: list[tuple[str, str, int]]
    ) -> dict[tuple[str, int], str]:
        await self._ensure_loaded()

        previews: dict[tuple[str, int], str] = {}
        # Deduplicate by (file_id, page_number).
        wanted: set[tuple[str, int]] = set()
        for _base_id, file_id, page_number in refs:
            if not file_id:
                continue
            try:
                pn = int(page_number)
            except Exception:
                continue
            wanted.add((str(file_id), pn))

        # Build per ref; caching is keyed by doc_id+page.
        for file_id, page_number in wanted:
            row = self._file_id_to_row.get(str(file_id))
            if not row:
                continue
            cache_key = (row.doc_id, int(page_number))
            cached = self._preview_cache.get(cache_key)
            if cached is not None:
                previews[(file_id, int(page_number))] = cached
                continue

            d = self._get_extraction_dir_for_doc(row.doc_id)
            if not d:
                continue
            chunks_jsonl = d / "rag" / "chunks.jsonl"
            preview = self._build_page_preview_from_chunks_jsonl(
                chunks_jsonl, int(page_number)
            )
            if preview:
                self._preview_cache[cache_key] = preview
                previews[(file_id, int(page_number))] = preview

        return previews

    def _resolve_figure_image_for_page(self, *, doc_id: str, page_number: int) -> str:
        d = self._get_extraction_dir_for_doc(doc_id)
        if not d:
            return ""
        norm = d / "normalized.json"
        if not norm.exists():
            return ""

        try:
            rec = json.loads(norm.read_text(encoding="utf-8"))
        except Exception:
            return ""

        # Map asset_id -> storage_uri for stable resolution.
        asset_uri_by_id: dict[str, str] = {}
        for img in rec.get("images") or []:
            if not isinstance(img, dict):
                continue
            asset_id = str(img.get("asset_id") or "")
            storage_uri = str(img.get("storage_uri") or "")
            if asset_id and storage_uri:
                asset_uri_by_id[asset_id] = storage_uri

        chosen_asset_id = ""
        for fig in rec.get("figures") or []:
            if not isinstance(fig, dict):
                continue
            page_index = fig.get("page_index")
            if not isinstance(page_index, (int, str)):
                continue
            try:
                pn = int(page_index)
            except Exception:
                continue
            if pn != int(page_number):
                continue
            asset_id = str(fig.get("image_asset_id") or "")
            if asset_id:
                chosen_asset_id = asset_id
                break

        if not chosen_asset_id:
            return ""

        storage_uri = asset_uri_by_id.get(chosen_asset_id) or ""
        if not storage_uri:
            return ""

        # The stored URI is often like:
        #   <any_extraction_root>/<run_dir>/_assets/<doc_id>/images/<sha>.jpg
        # `run_dir` can be any directory name; we currently resolve by matching `<doc_id>`.
        marker = f"_assets/{doc_id}/"
        idx = storage_uri.find(marker)
        if idx == -1:
            return ""
        tail = storage_uri[idx + len(marker) :]  # e.g. images/<sha>.jpg
        img_path = d / "_assets" / doc_id / tail
        if img_path.exists():
            return str(img_path)
        return ""

    async def get_hit_asset_info(
        self, hits: list[VectorSearchHit]
    ) -> list[HitAssetInfo]:
        await self._ensure_loaded()

        infos: list[HitAssetInfo] = []
        for h in hits:
            base_id = str(h.get("base_id") or "")
            file_id = str(h.get("file_id") or "")
            page_number = int(h.get("page_number") or 0)
            image_id = h.get("image_id")

            row = self._file_id_to_row.get(file_id)
            if not row:
                infos.append(
                    {
                        "status": "error",
                        "message": "file_id_not_mapped",
                        "knowledge_db_id": base_id,
                        "file_id": file_id,
                        "page_number": page_number,
                        "image_id": image_id,
                    }
                )
                continue

            pdf_path = self._pdf_path_for_filename(row.filename)
            if not pdf_path.exists():
                infos.append(
                    {
                        "status": "error",
                        "message": "pdf_not_found",
                        "knowledge_db_id": base_id,
                        "file_id": file_id,
                        "page_number": page_number,
                        "image_id": image_id,
                        "file_name": row.filename,
                    }
                )
                continue

            figure_path = self._resolve_figure_image_for_page(
                doc_id=row.doc_id, page_number=page_number
            )
            infos.append(
                {
                    "status": "success",
                    "knowledge_db_id": base_id,
                    "file_name": row.filename,
                    "file_id": file_id,
                    "page_number": page_number,
                    "image_id": image_id,
                    "file_url": str(pdf_path),
                    "image_url": figure_path,
                    # If figure_path is empty, replace_image_content() will drop it safely.
                    "image_ref": figure_path or None,
                }
            )

        return infos
