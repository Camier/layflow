from __future__ import annotations

import re
from dataclasses import dataclass

from app.retrieval.evidence_ledger import EvidenceLedger


_EVIDENCE_REF_RE = re.compile(r"\[E(?P<num>\d{1,})\]", flags=re.IGNORECASE)


@dataclass(frozen=True)
class CitationIntegrityReport:
    cited_ids: list[str]
    unknown_ids: list[str]
    uncited_ids: list[str]

    @property
    def ok(self) -> bool:
        return not self.unknown_ids


def extract_evidence_ids(text: str) -> list[str]:
    """Extract evidence references of the form [E01], [E12], [E100], ... in order (deduped).

    Normalization:
    - Accepts both [E1] and [E01] and normalizes to E01 for num < 100 (padding to 2 digits).
    - Uses E{num} (no padding) for num >= 100.
    """
    out: list[str] = []
    seen: set[str] = set()
    for m in _EVIDENCE_REF_RE.finditer(text or ""):
        num = m.group("num")
        if not num:
            continue
        try:
            n = int(num)
        except Exception:
            continue
        if n < 0:
            continue
        evid = f"E{n:02d}" if n < 100 else f"E{n}"
        if evid in seen:
            continue
        seen.add(evid)
        out.append(evid)
    return out


def _ledger_ids(ledger: EvidenceLedger) -> set[str]:
    return {
        str(it.evidence_id) for it in ledger.items if getattr(it, "evidence_id", None)
    }


def validate_citations(*, text: str, ledger: EvidenceLedger) -> CitationIntegrityReport:
    """Validate that every cited [E##] exists in the provided ledger.

    This does not claim semantic correctness, only anchor integrity:
    - prevents "fabricated evidence ids" in outputs
    - surfaces unused evidence in a retrieval bundle (useful in eval harnesses)
    """
    cited = extract_evidence_ids(text)
    known = _ledger_ids(ledger)

    unknown = sorted([c for c in cited if c not in known])
    uncited = sorted([k for k in known if k not in set(cited)])
    return CitationIntegrityReport(
        cited_ids=cited, unknown_ids=unknown, uncited_ids=uncited
    )


def require_valid_citations(*, text: str, ledger: EvidenceLedger) -> None:
    report = validate_citations(text=text, ledger=ledger)
    if report.unknown_ids:
        raise ValueError(f"Unknown evidence ids cited: {report.unknown_ids}")
