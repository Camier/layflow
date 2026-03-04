"""Evidence assembly for ChatService.

This module handles evidence ledger construction from Milvus hits,
image attachment, and bibliography formatting for RAG-based responses.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, cast

from app.core.config import settings
from app.core.logging import logger
from app.core.rag.provider_registry import get_evidence_blocks_provider

if TYPE_CHECKING:
    from app.core.rag.providers import EvidenceBlockHit


def build_evidence_ledger(
    hits: List["EvidenceBlockHit"],
    query: str,
    top_k_blocks: int = 24,
) -> Any:
    """Build an EvidenceLedger from Milvus hits.

    Args:
        hits: Milvus search hits
        query: Original query text
        top_k_blocks: Maximum number of evidence items

    Returns:
        EvidenceLedger instance
    """
    from app.retrieval.evidence_ledger import ledger_from_milvus_hits

    return ledger_from_milvus_hits(
        query=query,
        hits=cast("list[dict[str, Any]]", hits),
        max_items=max(50, int(top_k_blocks)),
    )


def hydrate_evidence_ledger(
    ledger: Any,
    datalab_root: Path,
    max_text_chars: int = 2400,
    max_html_chars: int = 4000,
    pair_captions: bool = True,
) -> None:
    """Hydrate an evidence ledger with content from DataLab extraction.

    Args:
        ledger: EvidenceLedger to hydrate
        datalab_root: Path to DataLab extraction directory
        max_text_chars: Maximum text characters per item
        max_html_chars: Maximum HTML characters per item
        pair_captions: Whether to pair figures/tables with captions
    """
    from app.retrieval.evidence_ledger import (
        hydrate_ledger_from_datalab_root,
        pair_figures_with_nearest_captions_from_datalab_root,
        pair_tables_with_nearest_captions_from_datalab_root,
    )

    if bool(getattr(settings, "rag_evidence_blocks_hydrate", True)):
        hydrate_ledger_from_datalab_root(
            ledger,
            datalab_root=datalab_root,
            max_text_chars=max_text_chars,
            max_html_chars=max_html_chars,
        )

    if pair_captions and bool(
        getattr(settings, "rag_evidence_blocks_pair_captions", True)
    ):
        pair_figures_with_nearest_captions_from_datalab_root(
            ledger, datalab_root=datalab_root
        )
        pair_tables_with_nearest_captions_from_datalab_root(
            ledger, datalab_root=datalab_root
        )


def format_evidence_for_prompt(
    ledger: Any,
    max_items: int = 20,
    max_text_chars: int = 600,
    citation_style: str = "apa",
    datalab_root: Optional[Path] = None,
) -> str:
    """Format evidence ledger and bibliography for LLM prompt.

    Args:
        ledger: EvidenceLedger to format
        max_items: Maximum items to include
        max_text_chars: Maximum text characters per item
        citation_style: Citation style (apa, mla, etc.)
        datalab_root: Optional path for bibliography attachment

    Returns:
        Formatted string for prompt injection
    """
    from app.retrieval.evidence_ledger import format_ledger_for_prompt
    from app.retrieval.bibliography import (
        attach_bibliography_from_datalab_root,
        format_bibliography_for_prompt,
    )

    # Attach bibliography if datalab_root provided
    if datalab_root:
        attach_bibliography_from_datalab_root(
            ledger,
            datalab_root=datalab_root,
            style=citation_style,
        )

    ledger_text = format_ledger_for_prompt(
        ledger,
        max_items=max_items,
        max_text_chars=max_text_chars,
    )
    bib_text = format_bibliography_for_prompt(
        ledger,
        style=citation_style,
        max_sources=12,
    )

    return ledger_text + ("\n" + bib_text if bib_text else "")


def extract_evidence_images(
    ledger: Any,
    datalab_root: Path,
    max_images: int = 6,
    max_image_bytes: int = 1_800_000,
) -> List[Any]:
    """Extract evidence images from DataLab extraction.

    Args:
        ledger: EvidenceLedger with items
        datalab_root: Path to DataLab extraction directory
        max_images: Maximum number of images
        max_image_bytes: Maximum bytes per image

    Returns:
        List of evidence image objects with data URLs
    """
    from app.retrieval.evidence_assets import extract_evidence_images_from_datalab

    try:
        return extract_evidence_images_from_datalab(
            ledger,
            datalab_root=datalab_root,
            max_images=max_images,
            max_image_bytes=max_image_bytes,
        )
    except Exception:
        logger.debug(
            "Non-critical evidence image attachment failed",
            exc_info=True,
        )
        return []


def append_evidence_images_to_content(
    content: List[Dict[str, Any]],
    images: List[Any],
) -> None:
    """Append evidence images to message content.

    Args:
        content: Content list to append to (modified in place)
        images: List of evidence image objects
    """
    if not images:
        return

    content.append(
        {
            "type": "text",
            "text": "EVIDENCE_IMAGES (use with the Evidence Ledger ids):",
        }
    )
    for im in images:
        label = f"[{im.evidence_id}] {im.block_type} image"
        if im.caption_hint:
            label += f" | hint: {im.caption_hint}"
        content.append(
            {
                "type": "text",
                "text": label,
            }
        )
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": im.data_url
                },
            }
        )


async def assemble_evidence_blocks(
    query: str,
    query_vecs: List[List[float]],
    cut_score: List[Dict[str, Any]],
    content: List[Dict[str, Any]],
) -> tuple[Any, int, float]:
    """Assemble evidence blocks from retrieval results.

    This is the main entry point for evidence assembly during chat.

    Args:
        query: User query text
        query_vecs: Query embedding vectors
        cut_score: Filtered retrieval candidates
        content: Content list to append evidence to (modified in place)

    Returns:
        Tuple of (evidence_ledger, evidence_block_hits, t_evidence_blocks_s)
    """
    evidence_ledger = None
    evidence_block_hits = 0
    t_evidence_blocks_s = 0.0

    if not bool(getattr(settings, "rag_evidence_blocks_enabled", False)):
        return evidence_ledger, evidence_block_hits, t_evidence_blocks_s

    if not query_vecs or not query:
        return evidence_ledger, evidence_block_hits, t_evidence_blocks_s

    try:
        prefilter_level = (
            str(
                getattr(
                    settings,
                    "rag_evidence_blocks_prefilter_level",
                    "doc",
                )
            )
            .strip()
            .lower()
        )
        max_file_ids = int(
            getattr(settings, "rag_evidence_blocks_max_file_ids", 24)
        )
        top_k_blocks = int(getattr(settings, "rag_evidence_blocks_top_k", 24))

        # Candidate set (dedupe, keep order)
        cand_file_ids: List[str] = []
        cand_pages: List[tuple[str, int]] = []
        seen_f: set[str] = set()
        seen_p: set[tuple[str, int]] = set()

        for s in cut_score:
            fid = str(s.get("file_id") or "").strip()
            pn = s.get("page_number")
            if not fid:
                continue
            try:
                pn_i = int(pn) if pn is not None else 0
            except Exception:
                pn_i = 0

            if prefilter_level == "page" and pn_i > 0:
                if fid not in seen_f:
                    seen_f.add(fid)
                    cand_file_ids.append(fid)
                key = (fid, pn_i)
                if key not in seen_p:
                    seen_p.add(key)
                    cand_pages.append(key)
            else:
                if fid not in seen_f:
                    seen_f.add(fid)
                    cand_file_ids.append(fid)

            if len(cand_file_ids) >= max_file_ids:
                break

        # Provider requires candidates
        if not cand_file_ids and not cand_pages:
            return evidence_ledger, evidence_block_hits, t_evidence_blocks_s

        t_ev = time.perf_counter()
        evidence_provider = get_evidence_blocks_provider()
        hits = await evidence_provider.search(
            query=query,
            dense_vecs=query_vecs,
            candidate_file_ids=cand_file_ids,
            candidate_pages=cand_pages if prefilter_level == "page" else None,
            top_k=top_k_blocks,
        )
        t_evidence_blocks_s = time.perf_counter() - t_ev

        if not hits:
            return evidence_ledger, evidence_block_hits, t_evidence_blocks_s

        # Build ledger
        datalab_root = Path(
            getattr(
                settings,
                "rag_evidence_blocks_datalab_root",
                "datalab_extraction",
            )
        )

        ledger = build_evidence_ledger(hits, query, top_k_blocks)
        evidence_ledger = ledger

        # Hydrate with content
        hydrate_evidence_ledger(
            ledger,
            datalab_root=datalab_root,
            max_text_chars=int(
                getattr(
                    settings,
                    "rag_evidence_blocks_prompt_max_text_chars",
                    600,
                )
            ) * 4,
            max_html_chars=4000,
        )

        # Format for prompt
        citation_style = (
            str(
                getattr(
                    settings,
                    "rag_evidence_blocks_citation_style",
                    "apa",
                )
            )
            .strip()
            .lower()
        )

        formatted = format_evidence_for_prompt(
            ledger,
            datalab_root=datalab_root,
            max_items=int(
                getattr(settings, "rag_evidence_blocks_prompt_max_items", 20)
            ),
            max_text_chars=int(
                getattr(settings, "rag_evidence_blocks_prompt_max_text_chars", 600)
            ),
            citation_style=citation_style,
        )
        content.append({"type": "text", "text": formatted})

        # Attach images if enabled
        if bool(getattr(settings, "rag_evidence_blocks_attach_images", True)):
            images = extract_evidence_images(
                ledger,
                datalab_root=datalab_root,
                max_images=int(
                    getattr(settings, "rag_evidence_blocks_max_images", 6)
                ),
                max_image_bytes=int(
                    getattr(settings, "rag_evidence_blocks_max_image_bytes", 1_800_000)
                ),
            )
            append_evidence_images_to_content(content, images)

        evidence_block_hits = len(hits)

    except Exception:
        logger.debug(
            "Non-critical evidence-blocks retrieval failed",
            exc_info=True,
        )

    return evidence_ledger, evidence_block_hits, t_evidence_blocks_s
