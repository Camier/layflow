from __future__ import annotations

"""Resolve DataLab evidence image assets for multimodal prompting.

This module is deliberately filesystem-only (no MinIO), because DataLab extractions
store figure assets on disk under:
  datalab_extraction/<doc_dirname>/_assets/<doc_id>/images/<sha256>.<ext>

The Evidence Ledger items already carry enough metadata (doc_dirname/doc_id + sha/filename)
to resolve these assets deterministically when present.
"""

import base64  # noqa: E402
import json  # noqa: E402
import mimetypes  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Optional  # noqa: E402

from app.retrieval.evidence_ledger import EvidenceLedger, EvidenceItem  # noqa: E402


_DEFAULT_IMAGE_BLOCK_TYPES = {"Figure", "Picture", "Table"}
_DEFAULT_MAX_IMAGE_BYTES = 1_800_000  # ~1.8MB per image (keeps prompts reasonable)


@dataclass(frozen=True)
class EvidenceImage:
    evidence_id: str
    block_type: str
    caption_hint: str
    data_url: str


def _normalize_sha256(value: str) -> str:
    v = (value or "").strip()
    if v.lower().startswith("sha256:"):
        v = v.split(":", 1)[1].strip()
    return v


def _guess_mime(path: Path) -> str:
    # mimetypes guesses based on extension; default to jpeg which is common in this corpus.
    mt, _enc = mimetypes.guess_type(str(path))
    if mt:
        return str(mt)
    suf = path.suffix.lower()
    if suf == ".png":
        return "image/png"
    if suf in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suf == ".webp":
        return "image/webp"
    return "image/jpeg"


def _resolve_doc_id(datalab_root: Path, doc_dirname: str, doc_id_hint: str) -> str:
    hint = (doc_id_hint or "").strip()
    if hint:
        return hint
    assets_dir = datalab_root / doc_dirname / "_assets"
    if not assets_dir.exists():
        return ""
    # If there's exactly one assets subdir, treat it as the doc_id.
    subdirs = [p.name for p in assets_dir.iterdir() if p.is_dir()]
    if len(subdirs) == 1:
        return str(subdirs[0])
    return ""


def _load_images_index(
    datalab_root: Path, doc_dirname: str
) -> dict[str, dict[str, Any]]:
    """Return mapping: filename -> image record from normalized.json (best-effort)."""
    normalized = datalab_root / doc_dirname / "normalized.json"
    if not normalized.exists():
        return {}
    try:
        obj = json.loads(normalized.read_text(encoding="utf-8"))
    except Exception:
        return {}
    imgs = obj.get("images") or []
    if not isinstance(imgs, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for it in imgs:
        if not isinstance(it, dict):
            continue
        fn = str(it.get("filename") or "").strip()
        if not fn:
            continue
        out[fn] = it
    return out


def _find_asset_path(
    *,
    datalab_root: Path,
    doc_dirname: str,
    doc_id: str,
    sha256_hex: str,
) -> Optional[Path]:
    if not (doc_dirname and doc_id and sha256_hex):
        # We still allow the non-canonical layout `.../_assets/images/<sha>.*` (no doc_id subdir).
        # In that case, doc_id may be empty or wrong, but we can still resolve by sha.
        pass

    # Candidate layouts observed in this repo's DataLab corpus:
    # 1) Canonical: datalab_extraction/<doc>/_assets/<doc_id>/images/<sha>.<ext>
    # 2) Alternate: datalab_extraction/<doc>/_assets/images/<sha>.<ext>
    candidates: list[Path] = []
    if doc_dirname and doc_id:
        candidates.append(datalab_root / doc_dirname / "_assets" / doc_id / "images")
    if doc_dirname:
        candidates.append(datalab_root / doc_dirname / "_assets" / "images")

    sha = _normalize_sha256(sha256_hex)
    if not sha:
        return None

    for images_dir in candidates:
        if not images_dir.exists():
            continue
        # Most assets are stored as "<sha>.<ext>". Try common extensions, then glob.
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            p = images_dir / (sha + ext)
            if p.exists():
                return p
        matches = sorted(images_dir.glob(sha + ".*"))
        if matches:
            return matches[0]
    return None


def _evidence_item_to_image_path(
    it: EvidenceItem,
    *,
    datalab_root: Path,
    images_index: Optional[dict[str, dict[str, Any]]] = None,
) -> Optional[Path]:
    doc_dirname = (it.doc_dirname or "").strip()
    if not doc_dirname:
        return None

    doc_id = _resolve_doc_id(datalab_root, doc_dirname, it.doc_id)
    if not doc_id:
        return None

    sha = _normalize_sha256(it.image_sha256)
    if sha:
        return _find_asset_path(
            datalab_root=datalab_root,
            doc_dirname=doc_dirname,
            doc_id=doc_id,
            sha256_hex=sha,
        )

    # Fallback: map filename -> asset_id via normalized.json.
    fn = (it.image_filename or "").strip()
    if not fn:
        return None
    idx = (
        images_index
        if images_index is not None
        else _load_images_index(datalab_root, doc_dirname)
    )
    rec = idx.get(fn) or {}
    asset_id = _normalize_sha256(str(rec.get("asset_id") or ""))
    if not asset_id:
        return None
    return _find_asset_path(
        datalab_root=datalab_root,
        doc_dirname=doc_dirname,
        doc_id=doc_id,
        sha256_hex=asset_id,
    )


def _image_file_to_data_url(path: Path, *, max_bytes: int) -> str:
    raw = path.read_bytes()
    if len(raw) > int(max_bytes):
        raise ValueError(
            f"Image too large: {len(raw)} bytes > max_bytes={int(max_bytes)} ({path})"
        )
    mime = _guess_mime(path)
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def extract_evidence_images_from_datalab(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_images: int = 6,
    max_image_bytes: int = _DEFAULT_MAX_IMAGE_BYTES,
    block_types: Optional[set[str]] = None,
) -> list[EvidenceImage]:
    """Resolve a small set of evidence images as base64 data URLs.

    This is best-effort and intentionally bounded:
    - only returns up to `max_images`
    - skips missing/oversized/unreadable files
    """
    if not ledger.items:
        return []
    if not datalab_root.exists():
        return []

    allowed_types = block_types or set(_DEFAULT_IMAGE_BLOCK_TYPES)
    max_images_i = max(0, int(max_images))
    if max_images_i <= 0:
        return []

    # If the ledger includes figure/table -> caption pairing relations, use caption text as the hint
    # for attached images. This is a high-ROI quality win for academic writing (captions are the
    # primary "what/why/where" explanation for visual blocks).
    evidence_by_id: dict[str, EvidenceItem] = {
        it.evidence_id: it for it in ledger.items if it.evidence_id
    }
    caption_for_visual: dict[str, str] = {}
    for rel in ledger.relations or []:
        if not isinstance(rel, dict):
            continue
        rtype = str(rel.get("type") or "").strip()
        if rtype == "figure_caption":
            fig_id = str(rel.get("figure_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if fig_id and cap_id and fig_id not in caption_for_visual:
                caption_for_visual[fig_id] = cap_id
        if rtype == "table_caption":
            tab_id = str(rel.get("table_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if tab_id and cap_id and tab_id not in caption_for_visual:
                caption_for_visual[tab_id] = cap_id

    out: list[EvidenceImage] = []
    seen: set[str] = set()
    images_index_cache: dict[str, dict[str, dict[str, Any]]] = {}

    for it in ledger.items:
        if len(out) >= max_images_i:
            break
        if it.evidence_id in seen:
            continue
        if (it.block_type or "") not in allowed_types:
            continue
        if not it.doc_dirname:
            continue

        images_index = images_index_cache.get(it.doc_dirname)
        if images_index is None:
            images_index = _load_images_index(datalab_root, it.doc_dirname)
            images_index_cache[it.doc_dirname] = images_index

        p = _evidence_item_to_image_path(
            it, datalab_root=datalab_root, images_index=images_index
        )
        if p is None:
            continue
        try:
            data_url = _image_file_to_data_url(p, max_bytes=int(max_image_bytes))
        except Exception:
            continue

        # Caption hint is a small snippet; do not bloat prompts.
        #
        # When possible, prefer the paired Caption block (often where numeric details live).
        cap_source = it
        paired_cap_id = caption_for_visual.get(str(it.evidence_id or ""))
        if paired_cap_id:
            paired_item = evidence_by_id.get(paired_cap_id)
            if paired_item is not None and (paired_item.text or "").strip():
                cap_source = paired_item

        cap = (cap_source.text or "").strip()
        if len(cap) > 200:
            cap = cap[:200].rstrip() + "..."
        out.append(
            EvidenceImage(
                evidence_id=str(it.evidence_id),
                block_type=str(it.block_type or ""),
                caption_hint=cap,
                data_url=data_url,
            )
        )
        seen.add(it.evidence_id)

    return out
