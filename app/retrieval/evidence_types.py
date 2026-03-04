"""Backward-compatible evidence type exports.

Canonical implementations live in `app.retrieval.evidence.models` and
`app.retrieval.evidence.anchor`. This module is kept as an import-stable facade
for existing call sites.
"""

from __future__ import annotations

from app.retrieval.evidence.anchor import make_anchor_id
from app.retrieval.evidence.models import EvidenceItem, EvidenceLedger

__all__ = ["EvidenceItem", "EvidenceLedger", "make_anchor_id"]
