"""Core data types for the Evidence Ledger system.

This module contains the fundamental data structures used for citation-grade
multimodal retrieval hits.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def make_anchor_id(*, file_id: str, page_number: int, block_id: str) -> str:
    """Create a stable anchor id for citation use.

    Format: "{file_id}::p{page_number}::{block_id}"
    """

    return f"{file_id}::p{int(page_number)}::{block_id}"


@dataclass
class EvidenceItem:
    """One retrieved evidence block."""

    evidence_id: str
    anchor_id: str

    file_id: str
    page_number: int
    block_id: str
    block_type: str

    doc_id: str = ""
    doc_dirname: str = ""

    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    score: float = 0.0

    # Evidence payload.
    text: str = ""
    html: str = ""

    # Image metadata if available.
    has_image: bool = False
    image_filename: str = ""
    image_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "anchor_id": self.anchor_id,
            "file_id": self.file_id,
            "doc_id": self.doc_id,
            "doc_dirname": self.doc_dirname,
            "page_number": int(self.page_number),
            "block_id": self.block_id,
            "block_type": self.block_type,
            "bbox": [float(x) for x in self.bbox],
            "score": float(self.score),
            "has_image": bool(self.has_image),
            "image_filename": self.image_filename,
            "image_sha256": self.image_sha256,
            "text": self.text,
            "html": self.html,
        }


@dataclass
class EvidenceLedger:
    """A retrieval result bundle that writer agents can cite against."""

    query: str
    items: list[EvidenceItem]

    schema_version: str = "v1"
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    notes: dict[str, Any] = field(default_factory=dict)
    relations: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "created_at": self.created_at,
            "query": self.query,
            "notes": self.notes,
            "relations": self.relations,
            "items": [it.to_dict() for it in self.items],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(
            self.to_dict(), indent=indent, sort_keys=True, ensure_ascii=False
        )


__all__ = [
    "EvidenceItem",
    "EvidenceLedger",
    "make_anchor_id",
]
