"""Caption pairing utilities for evidence items.

This module provides functions to attach caption blocks to Figure/Picture/Table
items using DataLab extractions.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.retrieval.evidence_types import EvidenceItem, EvidenceLedger, make_anchor_id
from app.retrieval.evidence_html import _cap, _html_to_text


# Block type constants
_IMAGE_BLOCK_TYPES = {"Figure", "Picture"}
_TABLE_BLOCK_TYPES = {"Table"}
_CAPTION_BLOCK_TYPE = "Caption"

# Caption detection constants
_CAPTIONISH_MAX_CHARS = 900
_CAPTIONISH_FIG_RE = re.compile(
    r"^(fig(?:ure)?|fig\.)\s*(s?\d+|[ivxlcdm]+)\b", flags=re.IGNORECASE
)
_CAPTIONISH_TAB_RE = re.compile(
    r"^(table|tab\.)\s*(s?\d+|[ivxlcdm]+)\b", flags=re.IGNORECASE
)


def _looks_like_captionish_text(text: str, *, kind: str) -> bool:
    """Heuristic: caption-like Text blocks when DataLab didn't label them as Caption.

    We keep this conservative to avoid pairing a random paragraph that references "Figure 2".
    """
    t = (text or "").strip()
    if not t:
        return False
    if len(t) > int(_CAPTIONISH_MAX_CHARS):
        return False
    if kind == "figure":
        return bool(_CAPTIONISH_FIG_RE.match(t))
    if kind == "table":
        return bool(_CAPTIONISH_TAB_RE.match(t))
    return False


def _bbox_valid(b: tuple[float, float, float, float]) -> bool:
    """Check if a bounding box is valid for pairing purposes."""
    try:
        x0, y0, x1, y1 = (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
    except Exception:
        return False
    # Allow 0..0 boxes (unknown) to count as invalid for pairing purposes.
    if x0 == 0.0 and y0 == 0.0 and x1 == 0.0 and y1 == 0.0:
        return False
    # Some extractions may have inverted coords; treat as invalid.
    return (x1 > x0) and (y1 > y0)


def _caption_match_cost(
    *,
    image_bbox: tuple[float, float, float, float],
    caption_bbox: tuple[float, float, float, float],
) -> float:
    """Lower is better."""
    ix0, iy0, ix1, iy1 = image_bbox
    cx0, cy0, cx1, cy1 = caption_bbox

    # Prefer captions below the image.
    below_gap = cy0 - iy1
    if below_gap >= 0.0:
        vertical_cost = below_gap
        below_bonus = 0.0
    else:
        # If caption is above image, still allow but penalize harder.
        vertical_cost = abs(cy1 - iy0) * 2.0
        below_bonus = 1.0

    # Encourage horizontal alignment (overlap).
    overlap = max(0.0, min(ix1, cx1) - max(ix0, cx0))
    img_w = max(1e-6, ix1 - ix0)
    cap_w = max(1e-6, cx1 - cx0)
    overlap_ratio = overlap / max(img_w, cap_w)
    horizontal_cost = (1.0 - overlap_ratio) * 0.25

    return float(vertical_cost + horizontal_cost + below_bonus)


def _caption_match_cost_table(
    *,
    table_bbox: tuple[float, float, float, float],
    caption_bbox: tuple[float, float, float, float],
) -> float:
    """Lower is better.

    Tables often have captions above the table ("Table 1 ..."), so we prefer above-table captions,
    but still allow below-table if it's the only available option.
    """
    tx0, ty0, tx1, ty1 = table_bbox
    cx0, cy0, cx1, cy1 = caption_bbox

    above_gap = ty0 - cy1
    if above_gap >= 0.0:
        vertical_cost = above_gap
        above_bonus = 0.0
    else:
        # Caption below table: penalize harder but allow.
        vertical_cost = abs(cy0 - ty1) * 2.0
        above_bonus = 1.0

    overlap = max(0.0, min(tx1, cx1) - max(tx0, cx0))
    tab_w = max(1e-6, tx1 - tx0)
    cap_w = max(1e-6, cx1 - cx0)
    overlap_ratio = overlap / max(tab_w, cap_w)
    horizontal_cost = (1.0 - overlap_ratio) * 0.25

    return float(vertical_cost + horizontal_cost + above_bonus)


def pair_figures_with_nearest_captions_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_caption_chars: int = 4000,
    prefer_same_page: bool = True,
) -> EvidenceLedger:
    """Attach nearest caption blocks to Figure/Picture items.

    Behavior
    - For each EvidenceItem with block_type in {"Figure","Picture"}:
      - scan on-disk DataLab chunks for Caption blocks in the same doc_dirname
      - pick the best caption on the same page (by bbox geometry) when possible
      - if the caption is not already in the ledger, append it as a new EvidenceItem
      - record a relation: {"type":"figure_caption", "figure":"E..", "caption":"E..", ...}

    This is meant to improve academic writing quality:
    - figures without captions are hard to cite precisely
    - captions often contain the "what/why" and numeric details
    """
    if not ledger.items:
        return ledger
    if not datalab_root.exists():
        return ledger

    # Existing anchors for de-dupe.
    anchor_to_item: dict[str, EvidenceItem] = {
        it.anchor_id: it for it in ledger.items if it.anchor_id
    }

    # Decide which doc_dirnames and pages we need captions for.
    needed_pages: dict[str, set[int]] = {}
    figure_items: list[EvidenceItem] = []
    for it in ledger.items:
        if it.block_type in _IMAGE_BLOCK_TYPES and it.doc_dirname:
            figure_items.append(it)
            needed_pages.setdefault(it.doc_dirname, set()).add(int(it.page_number))

    if not figure_items:
        return ledger

    # Load caption candidates per (doc_dirname, page_number).
    #
    # Primary candidates:
    # - block_type == "Caption"
    #
    # Fallback candidates (conservative):
    # - block_type == "Text" and the text *starts* with "Figure 1"/"Fig. S2"/etc.
    captions_by_doc_page: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for doc_dirname, pages in needed_pages.items():
        chunks = datalab_root / doc_dirname / "rag" / "chunks.jsonl"
        if not chunks.exists():
            continue
        try:
            with chunks.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    bt = str(obj.get("block_type") or "").strip()
                    page = obj.get("page")
                    if not isinstance(page, int):
                        continue
                    if prefer_same_page and int(page) not in pages:
                        continue
                    bid = str(obj.get("id") or "").strip()
                    if not bid:
                        continue
                    bbox_v = obj.get("bbox") or [0.0, 0.0, 0.0, 0.0]
                    try:
                        bbox = (
                            float(bbox_v[0]),
                            float(bbox_v[1]),
                            float(bbox_v[2]),
                            float(bbox_v[3]),
                        )
                    except Exception:
                        bbox = (0.0, 0.0, 0.0, 0.0)
                    html = str(obj.get("html") or "")
                    text = _cap(_html_to_text(html), int(max_caption_chars))
                    if not text.strip():
                        continue

                    is_caption = bt == _CAPTION_BLOCK_TYPE
                    is_captionish_text = (bt == "Text") and _looks_like_captionish_text(
                        text, kind="figure"
                    )
                    if not (is_caption or is_captionish_text):
                        continue

                    # Prefer real Caption blocks over heuristically-detected Text captions.
                    penalty = 0.0 if is_caption else 0.15
                    captions_by_doc_page.setdefault(
                        (doc_dirname, int(page)), []
                    ).append(
                        {
                            "block_id": bid,
                            "bbox": bbox,
                            "text": text,
                            "html": html,
                            "block_type": bt,
                            "penalty": penalty,
                        }
                    )
        except Exception:
            continue

    def _next_evidence_id() -> str:
        # Evidence IDs are for the *current ledger output*; stable anchors are anchor_id.
        return f"E{(len(ledger.items) + 1):02d}"

    for fig in figure_items:
        candidates = (
            captions_by_doc_page.get((fig.doc_dirname, int(fig.page_number)), []) or []
        )
        if not candidates:
            continue
        if not _bbox_valid(fig.bbox):
            # If we don't know the figure bbox, just pick the first caption on that page.
            best = min(candidates, key=lambda c: float(c.get("penalty") or 0.0))
        else:
            best = min(
                candidates,
                key=lambda c: (
                    _caption_match_cost(image_bbox=fig.bbox, caption_bbox=c["bbox"])
                    + float(c.get("penalty") or 0.0)
                ),
            )

        caption_block_id = str(best["block_id"])
        caption_anchor_id = make_anchor_id(
            file_id=fig.file_id,
            page_number=int(fig.page_number),
            block_id=caption_block_id,
        )

        caption_item = anchor_to_item.get(caption_anchor_id)
        if caption_item is None:
            caption_item = EvidenceItem(
                evidence_id=_next_evidence_id(),
                anchor_id=caption_anchor_id,
                file_id=fig.file_id,
                doc_id=fig.doc_id,
                doc_dirname=fig.doc_dirname,
                page_number=int(fig.page_number),
                block_id=caption_block_id,
                block_type=str(best.get("block_type") or _CAPTION_BLOCK_TYPE),
                bbox=best.get("bbox") or (0.0, 0.0, 0.0, 0.0),
                score=0.0,
                has_image=False,
                text=str(best.get("text") or ""),
                html=_cap(str(best.get("html") or ""), int(max_caption_chars)),
            )
            ledger.items.append(caption_item)
            anchor_to_item[caption_anchor_id] = caption_item

        ledger.relations.append(
            {
                "type": "figure_caption",
                "strategy": "same_page_nearest_bbox",
                "figure_evidence_id": fig.evidence_id,
                "figure_anchor_id": fig.anchor_id,
                "caption_evidence_id": caption_item.evidence_id,
                "caption_anchor_id": caption_item.anchor_id,
                "caption_block_type": caption_item.block_type,
            }
        )

    return ledger


def pair_tables_with_nearest_captions_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_caption_chars: int = 4000,
    prefer_same_page: bool = True,
) -> EvidenceLedger:
    """Attach nearest caption blocks to Table items (same doc/page)."""
    if not ledger.items:
        return ledger
    if not datalab_root.exists():
        return ledger

    anchor_to_item: dict[str, EvidenceItem] = {
        it.anchor_id: it for it in ledger.items if it.anchor_id
    }

    needed_pages: dict[str, set[int]] = {}
    table_items: list[EvidenceItem] = []
    for it in ledger.items:
        if it.block_type in _TABLE_BLOCK_TYPES and it.doc_dirname:
            table_items.append(it)
            needed_pages.setdefault(it.doc_dirname, set()).add(int(it.page_number))

    if not table_items:
        return ledger

    captions_by_doc_page: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for doc_dirname, pages in needed_pages.items():
        chunks = datalab_root / doc_dirname / "rag" / "chunks.jsonl"
        if not chunks.exists():
            continue
        try:
            with chunks.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    bt = str(obj.get("block_type") or "").strip()
                    page = obj.get("page")
                    if not isinstance(page, int):
                        continue
                    if prefer_same_page and int(page) not in pages:
                        continue
                    bid = str(obj.get("id") or "").strip()
                    if not bid:
                        continue
                    bbox_v = obj.get("bbox") or [0.0, 0.0, 0.0, 0.0]
                    try:
                        bbox = (
                            float(bbox_v[0]),
                            float(bbox_v[1]),
                            float(bbox_v[2]),
                            float(bbox_v[3]),
                        )
                    except Exception:
                        bbox = (0.0, 0.0, 0.0, 0.0)
                    html = str(obj.get("html") or "")
                    text = _cap(_html_to_text(html), int(max_caption_chars))
                    if not text.strip():
                        continue

                    is_caption = bt == _CAPTION_BLOCK_TYPE
                    is_captionish_text = (bt == "Text") and _looks_like_captionish_text(
                        text, kind="table"
                    )
                    if not (is_caption or is_captionish_text):
                        continue

                    penalty = 0.0 if is_caption else 0.15
                    captions_by_doc_page.setdefault(
                        (doc_dirname, int(page)), []
                    ).append(
                        {
                            "block_id": bid,
                            "bbox": bbox,
                            "text": text,
                            "html": html,
                            "block_type": bt,
                            "penalty": penalty,
                        }
                    )
        except Exception:
            continue

    def _next_evidence_id() -> str:
        return f"E{(len(ledger.items) + 1):02d}"

    for tab in table_items:
        candidates = (
            captions_by_doc_page.get((tab.doc_dirname, int(tab.page_number)), []) or []
        )
        if not candidates:
            continue
        if not _bbox_valid(tab.bbox):
            best = min(candidates, key=lambda c: float(c.get("penalty") or 0.0))
        else:
            best = min(
                candidates,
                key=lambda c: (
                    _caption_match_cost_table(
                        table_bbox=tab.bbox, caption_bbox=c["bbox"]
                    )
                    + float(c.get("penalty") or 0.0)
                ),
            )

        caption_block_id = str(best["block_id"])
        caption_anchor_id = make_anchor_id(
            file_id=tab.file_id,
            page_number=int(tab.page_number),
            block_id=caption_block_id,
        )

        caption_item = anchor_to_item.get(caption_anchor_id)
        if caption_item is None:
            caption_item = EvidenceItem(
                evidence_id=_next_evidence_id(),
                anchor_id=caption_anchor_id,
                file_id=tab.file_id,
                doc_id=tab.doc_id,
                doc_dirname=tab.doc_dirname,
                page_number=int(tab.page_number),
                block_id=caption_block_id,
                block_type=str(best.get("block_type") or _CAPTION_BLOCK_TYPE),
                bbox=best.get("bbox") or (0.0, 0.0, 0.0, 0.0),
                score=0.0,
                has_image=False,
                text=str(best.get("text") or ""),
                html=_cap(str(best.get("html") or ""), int(max_caption_chars)),
            )
            ledger.items.append(caption_item)
            anchor_to_item[caption_anchor_id] = caption_item

        ledger.relations.append(
            {
                "type": "table_caption",
                "strategy": "same_page_nearest_bbox",
                "table_evidence_id": tab.evidence_id,
                "table_anchor_id": tab.anchor_id,
                "caption_evidence_id": caption_item.evidence_id,
                "caption_anchor_id": caption_item.anchor_id,
                "caption_block_type": caption_item.block_type,
            }
        )

    return ledger


def hydrate_ledger_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_text_chars: int = 20000,
    max_html_chars: int = 20000,
) -> EvidenceLedger:
    """Best-effort: replace per-item text/html using on-disk DataLab blocks (chunks.jsonl)."""
    if not ledger.items:
        return ledger
    if not datalab_root.exists():
        return ledger

    wanted: dict[str, set[str]] = {}
    for it in ledger.items:
        if it.doc_dirname and it.block_id:
            wanted.setdefault(it.doc_dirname, set()).add(it.block_id)

    found: dict[tuple[str, str], dict[str, Any]] = {}

    for doc_dirname, block_ids in wanted.items():
        chunks = datalab_root / doc_dirname / "rag" / "chunks.jsonl"
        if not chunks.exists():
            continue
        remaining = set(block_ids)
        try:
            with chunks.open("r", encoding="utf-8") as f:
                for line in f:
                    if not remaining:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    bid = str(obj.get("id") or "").strip()
                    if bid and bid in remaining:
                        found[(doc_dirname, bid)] = obj
                        remaining.remove(bid)
        except Exception:
            continue

    for it in ledger.items:
        key = (it.doc_dirname, it.block_id)
        obj = found.get(key)
        if not obj:
            continue
        html = str(obj.get("html") or "")
        text = _html_to_text(html)
        it.html = _cap(html, int(max_html_chars))
        it.text = _cap(text, int(max_text_chars))

    return ledger


__all__ = [
    "pair_figures_with_nearest_captions_from_datalab_root",
    "pair_tables_with_nearest_captions_from_datalab_root",
    "hydrate_ledger_from_datalab_root",
    "_IMAGE_BLOCK_TYPES",
    "_TABLE_BLOCK_TYPES",
    "_CAPTION_BLOCK_TYPE",
]
