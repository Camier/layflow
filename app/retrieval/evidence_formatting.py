"""Formatting utilities for evidence ledger output.

This module provides functions to format evidence ledgers for prompt
consumption and human-readable markdown display.
"""

from __future__ import annotations

import json
from typing import Any

from app.retrieval.evidence_types import EvidenceItem, EvidenceLedger
from app.retrieval.evidence_html import (
    _cap,
    _extract_first_math_tag,
    _render_first_html_table_as_markdown,
)
from app.retrieval.evidence_caption_pairing import _TABLE_BLOCK_TYPES


def _display_items_relation_closed(
    ledger: EvidenceLedger,
    *,
    max_items: int,
) -> list[EvidenceItem]:
    """Select display items while keeping layout-block -> Caption pairs together.

    Rationale:
    - Writer agents/humans often set a small max_items (e.g., 10).
        - If we include a Figure/Picture/Table, its paired Caption is critical grounding evidence.
    - Pairing appends captions to ledger.items; naive truncation can hide captions.

    Policy:
    - Take up to `max_items` primary items from ledger.items in order.
        - For each included Figure/Picture/Table, also include its paired Caption item (if present),
          even if that causes a small overflow beyond `max_items`.
    """
    max_items_i = max(0, int(max_items))
    if max_items_i <= 0 or not ledger.items:
        return []

    evidence_by_id: dict[str, EvidenceItem] = {
        it.evidence_id: it for it in ledger.items if it.evidence_id
    }
    figure_to_caption: dict[str, str] = {}
    table_to_caption: dict[str, str] = {}
    for rel in ledger.relations:
        if rel.get("type") == "figure_caption":
            fig_id = str(rel.get("figure_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if fig_id and cap_id and fig_id not in figure_to_caption:
                figure_to_caption[fig_id] = cap_id
        if rel.get("type") == "table_caption":
            tab_id = str(rel.get("table_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if tab_id and cap_id and tab_id not in table_to_caption:
                table_to_caption[tab_id] = cap_id

    out: list[EvidenceItem] = []
    seen: set[str] = set()

    primary_count = 0
    for it in ledger.items:
        if primary_count >= max_items_i:
            break
        if it.evidence_id in seen:
            continue

        out.append(it)
        seen.add(it.evidence_id)
        primary_count += 1

        cap_id = figure_to_caption.get(it.evidence_id or "") or table_to_caption.get(
            it.evidence_id or ""
        )
        if cap_id and cap_id not in seen:
            cap_item = evidence_by_id.get(cap_id)
            if cap_item is not None:
                out.append(cap_item)
                seen.add(cap_id)

    return out


def format_ledger_for_prompt(
    ledger: EvidenceLedger,
    *,
    max_items: int = 20,
    max_text_chars: int = 600,
) -> str:
    """Compact prompt-friendly format that is easy to cite."""
    display_items = _display_items_relation_closed(ledger, max_items=int(max_items))

    evidence_by_id: dict[str, EvidenceItem] = {
        it.evidence_id: it for it in ledger.items if it.evidence_id
    }
    figure_to_caption: dict[str, str] = {}
    table_to_caption: dict[str, str] = {}
    for rel in ledger.relations:
        if rel.get("type") == "figure_caption":
            fig_id = str(rel.get("figure_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if fig_id and cap_id and fig_id not in figure_to_caption:
                figure_to_caption[fig_id] = cap_id
        if rel.get("type") == "table_caption":
            tab_id = str(rel.get("table_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if tab_id and cap_id and tab_id not in table_to_caption:
                table_to_caption[tab_id] = cap_id

    lines: list[str] = []
    lines.append(f"EVIDENCE_LEDGER {ledger.schema_version}")
    lines.append(f"created_at={ledger.created_at}")
    lines.append(f"query={json.dumps(ledger.query, ensure_ascii=False)}")
    lines.append(
        "citation_format=[E##] (only cite evidence items present in this ledger)"
    )
    if ledger.relations:
        # Keep this compact; writer agents can still dereference via Evidence IDs.
        pairs = []
        for rel in ledger.relations:
            if rel.get("type") == "figure_caption":
                pairs.append(
                    f"{rel.get('figure_evidence_id')}->{rel.get('caption_evidence_id')}"
                )
        if pairs:
            lines.append(f"relations_figure_caption={','.join(pairs)}")
        pairs = []
        for rel in ledger.relations:
            if rel.get("type") == "table_caption":
                pairs.append(
                    f"{rel.get('table_evidence_id')}->{rel.get('caption_evidence_id')}"
                )
        if pairs:
            lines.append(f"relations_table_caption={','.join(pairs)}")
    lines.append("")
    for it in display_items:
        snippet = _cap(it.text.strip(), int(max_text_chars))
        fields = [
            it.evidence_id,
            f"score={it.score:.4f}",
            f"type={it.block_type}",
            f"file_id={it.file_id}",
            f"page={it.page_number}",
            f"anchor_id={it.anchor_id}",
            f"snippet={json.dumps(snippet, ensure_ascii=False)}",
        ]

        # If this is a figure/picture with a paired caption, inline the caption text as a hint,
        # but keep it a separate evidence id so the writer can cite both precisely.
        cap_id = figure_to_caption.get(it.evidence_id or "") or table_to_caption.get(
            it.evidence_id or ""
        )
        if cap_id:
            cap_item = evidence_by_id.get(cap_id)
            cap_text = (cap_item.text if cap_item else "") or ""
            cap_snip = _cap(cap_text.strip(), min(int(max_text_chars), 240))
            fields.append(f"caption_ref={cap_id}")
            if cap_snip:
                fields.append(
                    f"caption_snippet={json.dumps(cap_snip, ensure_ascii=False)}"
                )

        if it.block_type == "Equation" and it.html and "<math" in it.html.lower():
            math = _extract_first_math_tag(it.html, max_chars=500)
            if math:
                fields.append(
                    f"math_snippet={json.dumps(_cap(math, 240), ensure_ascii=False)}"
                )

        # Tables: provide a compact, writer-friendly representation for prompts.
        # The markdown ledger already includes a full rendered table block; prompts should stay compact.
        if (
            it.block_type in _TABLE_BLOCK_TYPES
            and it.html
            and "<table" in it.html.lower()
        ):
            table_md, meta = _render_first_html_table_as_markdown(it.html)
            if table_md:
                fields.append(
                    "table_md_snippet="
                    + json.dumps(_cap(table_md.strip(), 480), ensure_ascii=False)
                )
            if meta:
                # Meta is small, structured and helps writer agents reason about table shape.
                fields.append(
                    "table_render_meta="
                    + json.dumps(meta, ensure_ascii=True, sort_keys=True)
                )

        lines.append(" | ".join(fields))
    return "\n".join(lines).strip() + "\n"


def format_ledger_markdown(
    ledger: EvidenceLedger,
    *,
    max_items: int = 20,
    max_text_chars: int = 800,
) -> str:
    """Human-readable (but still structured) output."""
    display_items = _display_items_relation_closed(ledger, max_items=int(max_items))

    evidence_by_id: dict[str, EvidenceItem] = {
        it.evidence_id: it for it in ledger.items if it.evidence_id
    }

    figure_to_caption: dict[str, str] = {}
    table_to_caption: dict[str, str] = {}
    for rel in ledger.relations:
        if rel.get("type") == "figure_caption":
            fig_id = str(rel.get("figure_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if fig_id and cap_id and fig_id not in figure_to_caption:
                figure_to_caption[fig_id] = cap_id
        if rel.get("type") == "table_caption":
            tab_id = str(rel.get("table_evidence_id") or "").strip()
            cap_id = str(rel.get("caption_evidence_id") or "").strip()
            if tab_id and cap_id and tab_id not in table_to_caption:
                table_to_caption[tab_id] = cap_id

    lines: list[str] = []
    lines.append(f"# Evidence Ledger ({ledger.schema_version})")
    lines.append("")
    lines.append(f"- created_at: `{ledger.created_at}`")
    lines.append(f"- query: {json.dumps(ledger.query, ensure_ascii=False)}")
    lines.append("- citation format: use `[E##]` next to each claim you make")
    if ledger.relations:
        lines.append("")
        lines.append("## Relations")
        lines.append("")
        for rel in ledger.relations:
            if rel.get("type") == "figure_caption":
                lines.append(
                    f"- figure_caption: `{rel.get('figure_evidence_id')}` -> `{rel.get('caption_evidence_id')}`"
                )
            if rel.get("type") == "table_caption":
                lines.append(
                    f"- table_caption: `{rel.get('table_evidence_id')}` -> `{rel.get('caption_evidence_id')}`"
                )
    lines.append("")
    lines.append("## Items")
    lines.append("")
    for it in display_items:
        lines.append(f"### {it.evidence_id}")
        lines.append("")
        lines.append(f"- score: `{it.score:.6f}`")
        lines.append(f"- anchor_id: `{it.anchor_id}`")
        lines.append(f"- file_id: `{it.file_id}`")
        if it.doc_id:
            lines.append(f"- doc_id: `{it.doc_id}`")
        if it.doc_dirname:
            lines.append(f"- doc_dirname: `{it.doc_dirname}`")
        lines.append(f"- page_number: `{it.page_number}`")
        lines.append(f"- block_type: `{it.block_type}`")
        lines.append(f"- block_id: `{it.block_id}`")
        lines.append(f"- bbox: `{list(it.bbox)}`")
        if it.has_image:
            lines.append(f"- image_filename: `{it.image_filename}`")
            lines.append(f"- image_sha256: `{it.image_sha256}`")

        # If this is a figure/picture and we paired it with a caption, inline a hint here for humans.
        # The caption is still a separate evidence item and should be cited separately when used.
        cap_id = figure_to_caption.get(it.evidence_id or "") or table_to_caption.get(
            it.evidence_id or ""
        )
        if cap_id:
            cap_item = evidence_by_id.get(cap_id)
            cap_text = (cap_item.text if cap_item else "") or ""
            cap_snip = _cap(cap_text.strip(), 240)
            lines.append(f"- caption_ref: `{cap_id}`")
            if cap_item and cap_item.anchor_id:
                lines.append(f"- caption_anchor_id: `{cap_item.anchor_id}`")
            if cap_item and cap_item.block_id:
                lines.append(f"- caption_block_id: `{cap_item.block_id}`")
            if cap_item:
                lines.append(f"- caption_page_number: `{cap_item.page_number}`")
            if cap_snip:
                lines.append("")
                lines.append("Caption hint (still cite the caption item separately):")
                lines.append("")
                lines.append("```text")
                lines.append(cap_snip)
                lines.append("```")
        lines.append("")

        # Tables are high-value evidence for academic writing, but raw HTML is awkward for writers.
        # Render a best-effort Markdown table preview (stdlib-only, no heavy deps) to improve usability.
        if it.block_type in _TABLE_BLOCK_TYPES and it.html:
            table_md, table_meta = _render_first_html_table_as_markdown(it.html)
            if table_md:
                lines.append(
                    "Rendered table (best-effort; cite the Table block as evidence):"
                )
                lines.append("")
                if table_meta:
                    lines.append(
                        "- table_render_meta: `"
                        + json.dumps(table_meta, ensure_ascii=True, sort_keys=True)
                        + "`"
                    )
                lines.append("")
                lines.append("```markdown")
                lines.append(_cap(table_md, 6000).rstrip())
                lines.append("```")
                lines.append("")

        if it.block_type == "Equation" and it.html and "<math" in it.html.lower():
            math = _extract_first_math_tag(it.html, max_chars=2000)
            if math:
                lines.append(
                    "Math (from `<math>` tag; may contain TeX or MathML; may be truncated):"
                )
                lines.append("")
                lines.append("```xml")
                lines.append(_cap(math, 2000).rstrip())
                lines.append("```")
                lines.append("")

        snippet = _cap(it.text.strip(), int(max_text_chars))
        if snippet:
            lines.append("```text")
            lines.append(snippet)
            lines.append("```")
        else:
            lines.append("_No text available in this item._")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


__all__ = [
    "format_ledger_for_prompt",
    "format_ledger_markdown",
    "_display_items_relation_closed",
]
