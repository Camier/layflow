"""Evidence Ledger: a citation-grade container for multimodal retrieval hits.

Goals
- Provide stable, machine-readable evidence items (anchors) to feed writer agents.
- Make citations auditable: every claim should reference one or more Evidence IDs.
- Keep enough metadata to re-open the exact block on disk (DataLab extraction) or in Milvus.

Non-goals
- This module does not implement retrieval itself (Milvus providers do that).
- This module does not do named-entity extraction (explicitly out of scope for this repo).

Architecture
- This module serves as a facade that re-exports all public symbols from submodules:
  - evidence_types: Core dataclasses (EvidenceItem, EvidenceLedger) and make_anchor_id
  - evidence_html: HTML parsing and conversion utilities
  - evidence_caption_pairing: Functions to pair figures/tables with captions
  - evidence_formatting: Output formatting functions

All imports from app.retrieval.evidence_ledger remain backward compatible.
"""

from __future__ import annotations

from typing import Any, Iterable

# Core types
from app.retrieval.evidence_types import (
    EvidenceItem,
    EvidenceLedger,
    make_anchor_id,
)

# HTML utilities (mostly internal, but exported for advanced use)
from app.retrieval.evidence_html import (
    _HTMLTableParser,
    _render_first_html_table_as_markdown,
    _html_to_text,
    _cap,
    _extract_first_math_tag,
)

# Caption pairing
from app.retrieval.evidence_caption_pairing import (
    pair_figures_with_nearest_captions_from_datalab_root,
    pair_tables_with_nearest_captions_from_datalab_root,
    hydrate_ledger_from_datalab_root,
    _IMAGE_BLOCK_TYPES,
    _TABLE_BLOCK_TYPES,
    _CAPTION_BLOCK_TYPE,
)

# Formatting
from app.retrieval.evidence_formatting import (
    format_ledger_for_prompt,
    format_ledger_markdown,
    _display_items_relation_closed,
)


def ledger_from_milvus_hits(
    *,
    query: str,
    hits: Iterable[dict[str, Any]],
    max_items: int = 50,
    text_field: str = "text_preview",
    html_field: str = "html_preview",
) -> EvidenceLedger:
    """Build a ledger from MilvusClient hit dicts.

    Expected hit shape is the simplified output emitted by:
    - scripts/test_rag_pipeline.py (Milvus evidence-block probe output)
    """

    items: list[EvidenceItem] = []
    for i, h in enumerate(hits, start=1):
        if len(items) >= int(max_items):
            break

        file_id = str(h.get("file_id") or "")
        page_number = int(h.get("page_number") or 0)
        block_id = str(h.get("block_id") or "")
        block_type = str(h.get("block_type") or "")
        doc_id = str(h.get("doc_id") or "")
        doc_dirname = str(h.get("doc_dirname") or "")

        bbox_v = h.get("bbox") or [0.0, 0.0, 0.0, 0.0]
        try:
            bbox = (
                float(bbox_v[0]),
                float(bbox_v[1]),
                float(bbox_v[2]),
                float(bbox_v[3]),
            )
        except Exception:
            bbox = (0.0, 0.0, 0.0, 0.0)

        score = float(h.get("score") or 0.0)
        has_image = bool(h.get("has_image") or False)
        image_filename = str(h.get("image_filename") or "")
        image_sha256 = str(h.get("image_sha256") or "")

        text = str(h.get(text_field) or "")
        html = str(h.get(html_field) or "")

        evidence_id = f"E{i:02d}"
        anchor_id = make_anchor_id(
            file_id=file_id, page_number=page_number, block_id=block_id
        )
        items.append(
            EvidenceItem(
                evidence_id=evidence_id,
                anchor_id=anchor_id,
                file_id=file_id,
                doc_id=doc_id,
                doc_dirname=doc_dirname,
                page_number=page_number,
                block_id=block_id,
                block_type=block_type,
                bbox=bbox,
                score=score,
                has_image=has_image,
                image_filename=image_filename,
                image_sha256=image_sha256,
                text=text,
                html=html,
            )
        )

    return EvidenceLedger(query=str(query), items=items)


__all__ = [
    # Core types
    "EvidenceItem",
    "EvidenceLedger",
    "make_anchor_id",
    # Factory
    "ledger_from_milvus_hits",
    # Caption pairing
    "pair_figures_with_nearest_captions_from_datalab_root",
    "pair_tables_with_nearest_captions_from_datalab_root",
    "hydrate_ledger_from_datalab_root",
    # Formatting
    "format_ledger_for_prompt",
    "format_ledger_markdown",
    # Internal utilities (for advanced use)
    "_HTMLTableParser",
    "_render_first_html_table_as_markdown",
    "_html_to_text",
    "_cap",
    "_extract_first_math_tag",
    "_display_items_relation_closed",
    "_IMAGE_BLOCK_TYPES",
    "_TABLE_BLOCK_TYPES",
    "_CAPTION_BLOCK_TYPE",
]
