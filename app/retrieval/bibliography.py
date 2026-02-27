from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from app.core.logging import logger
from app.retrieval.evidence_ledger import EvidenceLedger


@dataclass(frozen=True)
class BibRecord:
    """Bibliographic metadata for a DataLab-extracted document."""

    doc_dirname: str
    title: str
    authors: list[str]
    publication_year: Optional[int]
    venue: str
    doi: str
    source_path: str


_DEGREE_SUFFIXES = (
    "ph.d.",
    "md",
    "m.d.",
    "msc",
    "m.sc.",
    "bsc",
    "b.sc.",
    "frs",
    "f.r.s.",
    "fras",
    "f.r.a.s.",
)


def _clean_author_token(token: str) -> str:
    t = (token or "").strip()
    if not t:
        return ""
    # Drop leading titles.
    t = re.sub(r"^(dr|prof|mr|mrs|ms)\.?\s+", "", t, flags=re.IGNORECASE).strip()
    # Remove parenthetical suffixes.
    t = re.sub(r"\([^)]*\)$", "", t).strip()
    # Collapse spaces.
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _strip_degree_suffixes(name: str) -> str:
    t = (name or "").strip()
    if not t:
        return ""
    # Common pattern: "NAME, M.D." or "NAME, Ph.D."
    if "," in t:
        parts = [p.strip() for p in t.split(",") if p.strip()]
        if parts:
            base = parts[0]
            tail = " ".join(parts[1:]).lower()
            for suf in _DEGREE_SUFFIXES:
                if suf in tail:
                    return base
    return t


def _author_to_apa(name: str) -> str:
    """Best-effort author normalization into APA-ish "Last, F. M." format.

    DataLab authors are often noisy (degrees, all-caps, initials), so this is intentionally
    conservative: if we can't parse a plausible "last name", we return the cleaned input.
    """
    raw = _clean_author_token(_strip_degree_suffixes(name))
    if not raw:
        return ""

    # If format looks like "L. PAPPE" or "A. F. Wiegmann", treat last token as last name.
    tokens = raw.replace(",", " ").split()
    if len(tokens) >= 2:
        last = tokens[-1]
        firsts = tokens[:-1]
        # Normalize last name casing while preserving internal hyphens/apostrophes.
        last_norm = last[:1].upper() + last[1:].lower() if last.isupper() else last
        initials: list[str] = []
        for t in firsts:
            t = t.strip()
            if not t:
                continue
            # Keep existing initial forms "A." or convert "Albert" -> "A."
            if len(t) == 2 and t.endswith(".") and t[0].isalpha():
                initials.append(t.upper())
            elif len(t) == 1 and t.isalpha():
                initials.append(t.upper() + ".")
            elif t[0].isalpha():
                initials.append(t[0].upper() + ".")
        if initials:
            return f"{last_norm}, {' '.join(initials)}"

    return raw


def _format_authors_apa(authors: list[str]) -> str:
    a = [_author_to_apa(x) for x in (authors or [])]
    a = [x for x in a if x.strip()]
    if not a:
        return ""
    if len(a) == 1:
        return a[0]
    if len(a) == 2:
        return f"{a[0]} & {a[1]}"

    # APA 7: up to 20 authors; if >20: first 19, ellipsis, last.
    if len(a) > 20:
        a = a[:19] + ["..."] + [a[-1]]

    return ", ".join(a[:-1]) + f", & {a[-1]}"


def _title_sentence_case(title: str) -> str:
    t = (title or "").strip()
    if not t:
        return ""
    t = re.sub(r"\s+", " ", t)
    # Minimal: capitalize first character only; keep rest as-is (DataLab titles may be all-caps).
    return t[:1].upper() + t[1:].lower() if t.isupper() else t


def _normalize_doi(doi: str) -> str:
    d = (doi or "").strip()
    if not d:
        return ""
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d, flags=re.IGNORECASE).strip()
    return d


def _load_json(path: Path) -> Optional[dict[str, Any]]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    return obj


def load_bibrecord_from_datalab_root(
    *, datalab_root: Path, doc_dirname: str
) -> Optional[BibRecord]:
    """Load bibliographic metadata for a doc from DataLab extraction files."""
    doc_dirname = str(doc_dirname or "").strip()
    if not doc_dirname:
        return None
    base = datalab_root / doc_dirname
    if not base.exists():
        return None

    # Primary source: extracted/extraction.json
    primary = base / "extracted" / "extraction.json"
    obj = _load_json(primary) if primary.exists() else None
    source_path = str(primary) if obj else ""

    # Fallback: normalized.json -> metadata
    if obj is None:
        normalized = base / "normalized.json"
        norm = _load_json(normalized) if normalized.exists() else None
        md = (norm or {}).get("metadata") if isinstance(norm, dict) else None
        obj = md if isinstance(md, dict) else None
        source_path = str(normalized) if obj else ""

    if not obj:
        return None

    title = str(obj.get("title") or "").strip()
    authors_v = obj.get("authors") or []
    authors = (
        [str(a).strip() for a in authors_v if str(a).strip()]
        if isinstance(authors_v, list)
        else []
    )
    venue = str(obj.get("venue") or "").strip()
    doi = str(obj.get("doi") or "").strip()

    year = obj.get("publication_year")
    publication_year: Optional[int]
    try:
        publication_year = int(year) if year is not None else None
    except Exception:
        publication_year = None

    return BibRecord(
        doc_dirname=doc_dirname,
        title=title,
        authors=authors,
        publication_year=publication_year,
        venue=venue,
        doi=doi,
        source_path=source_path,
    )


def format_apa(record: BibRecord) -> str:
    authors = _format_authors_apa(record.authors)
    year = str(record.publication_year) if record.publication_year else "n.d."
    title = _title_sentence_case(record.title)
    venue = (record.venue or "").strip()
    doi = _normalize_doi(record.doi)
    doi_part = f" https://doi.org/{doi}" if doi else ""

    parts: list[str] = []
    if authors:
        parts.append(f"{authors}.")
    parts.append(f"({year}).")
    if title:
        parts.append(f"{title}.")
    if venue:
        parts.append(f"{venue}.")
    if doi_part:
        parts.append(doi_part.strip())
    return " ".join(parts).strip()


def format_ieee(record: BibRecord) -> str:
    # IEEE formatting is varied; we keep a minimal, stable style that includes the key identifiers.
    authors = [x.strip() for x in (record.authors or []) if x and x.strip()]
    authors_s = ", ".join(authors) if authors else ""
    title = (record.title or "").strip().strip(".")
    venue = (record.venue or "").strip().strip(".")
    year = str(record.publication_year) if record.publication_year else ""
    doi = _normalize_doi(record.doi)

    parts: list[str] = []
    if authors_s:
        parts.append(authors_s + ",")
    if title:
        parts.append(f'"{title},"')
    if venue:
        parts.append(venue + ",")
    if year:
        parts.append(year + ".")
    if doi:
        parts.append(f"doi: {doi}.")
    return " ".join(parts).strip()


def _unique_doc_dirnames_in_ledger(ledger: EvidenceLedger) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for it in ledger.items:
        d = str(getattr(it, "doc_dirname", "") or "").strip()
        if not d or d in seen:
            continue
        seen.add(d)
        out.append(d)
    return out


def attach_bibliography_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    style: str = "apa",
) -> EvidenceLedger:
    """Populate ledger.notes["bibliography"] with joined per-doc citations."""
    style = (style or "apa").strip().lower()
    doc_dirnames = _unique_doc_dirnames_in_ledger(ledger)
    sources: list[dict[str, Any]] = []
    for doc_dirname in doc_dirnames:
        rec = load_bibrecord_from_datalab_root(
            datalab_root=datalab_root, doc_dirname=doc_dirname
        )
        if rec is None:
            continue
        if style == "ieee":
            citation = format_ieee(rec)
        else:
            citation = format_apa(rec)
        sources.append(
            {
                "doc_dirname": rec.doc_dirname,
                "title": rec.title,
                "publication_year": rec.publication_year,
                "doi": _normalize_doi(rec.doi),
                "venue": rec.venue,
                "authors": rec.authors,
                "citation": citation,
                "source_path": rec.source_path,
            }
        )

    ledger.notes.setdefault("bibliography", {})
    ledger.notes["bibliography"] = {"style": style, "sources": sources}
    return ledger


def format_bibliography_for_prompt(
    ledger: EvidenceLedger,
    *,
    style: str = "apa",
    max_sources: int = 12,
) -> str:
    """Compact prompt section listing bibliography entries for docs present in the ledger."""
    style = (style or "apa").strip().lower()
    bib = ledger.notes.get("bibliography") if isinstance(ledger.notes, dict) else None
    sources = (bib or {}).get("sources") if isinstance(bib, dict) else None
    if not isinstance(sources, list) or not sources:
        return ""

    lines: list[str] = []
    lines.append(f"BIBLIOGRAPHY style={style}")
    used = 0
    for s in sources:
        if used >= int(max_sources):
            break
        if not isinstance(s, dict):
            continue
        doc_dirname = str(s.get("doc_dirname") or "").strip()
        citation = str(s.get("citation") or "").strip()
        if not citation:
            continue
        # Keep this strict and easy to parse for a writer agent.
        doc_q = json.dumps(doc_dirname, ensure_ascii=False)
        cit_q = json.dumps(citation, ensure_ascii=False)
        lines.append(f"- doc_dirname={doc_q} | citation={cit_q}")
        used += 1
    return "\n".join(lines).strip() + ("\n" if lines else "")


def debug_log_missing_bib(ledger: EvidenceLedger, *, datalab_root: Path) -> None:
    """Optional helper: log missing bib metadata for docs present in the ledger."""
    missing: list[str] = []
    for d in _unique_doc_dirnames_in_ledger(ledger):
        rec = load_bibrecord_from_datalab_root(datalab_root=datalab_root, doc_dirname=d)
        if rec is None:
            missing.append(d)
    if missing:
        logger.debug(
            "Missing bibliography for %d doc_dirnames: %s", len(missing), missing[:20]
        )
