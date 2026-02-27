"""Evidence ledger package - citation-grade containers for multimodal retrieval.

This package provides stable, machine-readable evidence items (anchors) to feed
writer agents, with auditable citations and full metadata for re-opening blocks.

Package Structure:
    evidence/
    ├── models.py      # EvidenceItem, EvidenceLedger dataclasses
    ├── anchor.py      # make_anchor_id(), AnchorId parser
    ├── geometry.py    # BBox utilities, caption matching cost
    ├── cache.py       # EvidenceBlockCache with LRU+TTL
    └── __init__.py    # Re-exports

Classes:
    EvidenceItem: One retrieved evidence block
        - evidence_id, anchor_id: Stable identifiers
        - file_id, page_number, block_id: Location
        - text, html: Content
        - has_image, image_filename: Image metadata

    EvidenceLedger: A retrieval result bundle
        - query: Original query text
        - items: List of EvidenceItem
        - relations: Figure-caption, table-caption pairs

    AnchorId: Parsed anchor ID components
        - file_id, page_number, block_id
        - parse(): Class method to parse anchor strings

    EvidenceBlockCache: Thread-safe LRU cache for DataLab blocks
        - get_blocks_for_doc(): Get all blocks for a document
        - get_block(): Get single block by ID
        - TTL-based expiration (default 5 min)

Functions:
    make_anchor_id(file_id, page_number, block_id): Create stable anchor
    get_evidence_cache(): Get global cache singleton

Usage:
    from app.retrieval.evidence import (
        EvidenceItem, EvidenceLedger,
        make_anchor_id, AnchorId,
        EvidenceBlockCache, get_evidence_cache,
    )

    # Create anchor
    anchor = make_anchor_id(file_id="doc123", page_number=5, block_id="block_0")

    # Use cache
    cache = get_evidence_cache()
    blocks = cache.get_blocks_for_doc(datalab_root, "document_dir")
"""

from .models import EvidenceItem, EvidenceLedger
from .anchor import make_anchor_id, AnchorId, make_evidence_id
from .cache import EvidenceBlockCache, get_evidence_cache, CacheStats

__all__ = [
    # Models
    "EvidenceItem",
    "EvidenceLedger",
    # Anchor utilities
    "make_anchor_id",
    "make_evidence_id",
    "AnchorId",
    # Caching
    "EvidenceBlockCache",
    "get_evidence_cache",
    "CacheStats",
]
