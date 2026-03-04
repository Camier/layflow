"""Anchor ID generation and parsing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import uuid


@dataclass(frozen=True)
class AnchorId:
    """Parsed anchor ID components."""

    file_id: str
    page_number: int
    block_id: str

    @classmethod
    def parse(cls, anchor_id: str) -> Optional["AnchorId"]:
        """Parse an anchor ID string into components.

        Expected format: "{file_id}::p{page_number}::{block_id}"
        """
        if not anchor_id:
            return None
        parts = anchor_id.split("::")
        if len(parts) != 3:
            return None
        file_id = parts[0]
        page_part = parts[1]
        block_id = parts[2]

        if not page_part.startswith("p"):
            return None
        try:
            page_number = int(page_part[1:])
        except ValueError:
            return None

        return cls(file_id=file_id, page_number=page_number, block_id=block_id)

    def __str__(self) -> str:
        return f"{self.file_id}::p{self.page_number}::{self.block_id}"


def make_anchor_id(*, file_id: str, page_number: int, block_id: str) -> str:
    """Create a stable anchor id for citation use."""
    return f"{file_id}::p{int(page_number)}::{block_id}"


def make_evidence_id() -> str:
    """Generate a unique evidence ID."""
    return f"e_{uuid.uuid4().hex[:12]}"
