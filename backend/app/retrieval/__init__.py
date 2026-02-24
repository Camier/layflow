"""Retrieval module for RAG pipeline components.

This module provides:
    - evidence: Citation-grade evidence containers with caching
    - evidence_ledger: Legacy evidence ledger (re-exports from evidence package)
    - retrieval utilities: Message handling, file conversion, embeddings

Package Structure:
    retrieval/
    ├── evidence/          # NEW: Modular evidence package
    │   ├── models.py      # EvidenceItem, EvidenceLedger
    │   ├── anchor.py      # make_anchor_id, AnchorId
    │   ├── geometry.py    # BBox utilities
    │   ├── cache.py       # EvidenceBlockCache with LRU+TTL
    │   └── __init__.py    # Re-exports
    ├── evidence_ledger.py # Legacy (re-exports from evidence/)
    ├── evidence_assets.py # Image extraction from DataLab
    ├── citation_integrity.py # Citation validation
    ├── bibliography.py    # Bibliography formatting
    ├── convert_file.py    # File conversion utilities
    ├── get_embedding.py   # Embedding client
    ├── message.py         # Chat history retrieval
    ├── thesis_images.py   # Thesis image utilities
    ├── extraction_context.py # Extraction context
    └── utils.py           # General utilities
"""

# Evidence package (primary)
from app.retrieval.evidence import (
    EvidenceItem,
    EvidenceLedger,
    make_anchor_id,
    AnchorId,
    EvidenceBlockCache,
    get_evidence_cache,
)

__all__ = [
    # Evidence models
    "EvidenceItem",
    "EvidenceLedger",
    # Anchor utilities
    "make_anchor_id",
    "AnchorId",
    # Caching
    "EvidenceBlockCache",
    "get_evidence_cache",
]
