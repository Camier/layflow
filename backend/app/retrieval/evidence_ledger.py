from __future__ import annotations

"""Evidence Ledger: a citation-grade container for multimodal retrieval hits.

Goals
- Provide stable, machine-readable evidence items (anchors) to feed writer agents.
- Make citations auditable: every claim should reference one or more Evidence IDs.
- Keep enough metadata to re-open the exact block on disk (DataLab extraction) or in Milvus.

Non-goals
- This module does not implement retrieval itself (Milvus providers do that).
- This module does not do named-entity extraction (explicitly out of scope for this repo).
"""

import json  # noqa: E402
import re  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from html import unescape as _html_unescape  # noqa: E402
from html.parser import HTMLParser  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Iterable  # noqa: E402


_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", flags=re.IGNORECASE)
_IMG_ALT_RE = re.compile(r"\balt\s*=\s*\"([^\"]{0,2000})\"", flags=re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")

_IMAGE_BLOCK_TYPES = {"Figure", "Picture"}
_TABLE_BLOCK_TYPES = {"Table"}
_CAPTION_BLOCK_TYPE = "Caption"

_CAPTIONISH_MAX_CHARS = 900
_CAPTIONISH_FIG_RE = re.compile(
    r"^(fig(?:ure)?|fig\.)\s*(s?\d+|[ivxlcdm]+)\b", flags=re.IGNORECASE
)
_CAPTIONISH_TAB_RE = re.compile(
    r"^(table|tab\.)\s*(s?\d+|[ivxlcdm]+)\b", flags=re.IGNORECASE
)

_MATH_TAG_RE = re.compile(r"(<math\b.*?</math>)", flags=re.IGNORECASE | re.DOTALL)


def _looks_like_captionish_text(text: str, *, kind: str) -> bool:
    """Heuristic: caption-like Text blocks when DataLab didn't label them as Caption.

    We keep this conservative to avoid pairing a random paragraph that references "Figure 2".
    """
    t = (text or "").strip()
    if not t:
        return False
    if len(t) > int(_CAPTIONISH_MAX_CHARS):
        return False
    if kind == "figure":
        return bool(_CAPTIONISH_FIG_RE.match(t))
    if kind == "table":
        return bool(_CAPTIONISH_TAB_RE.match(t))
    return False


def _extract_first_math_tag(html: str, *, max_chars: int = 2000) -> str:
    """Return the first <math>...</math> substring (best-effort)."""
    if not html:
        return ""
    m = _MATH_TAG_RE.search(html)
    if not m:
        return ""
    s = m.group(1).strip()
    return _cap(s, int(max_chars))


class _HTMLTableParser(HTMLParser):
    """Best-effort HTML table parser (stdlib-only).

    We keep this intentionally lightweight to avoid pulling in heavy deps (bs4/pandas).
    It's not meant to be a perfect HTML renderer; it's a utility to make Table blocks
    usable for citation-grade writing.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._in_table = False
        self._in_tr = False
        self._in_cell = False
        self._cell_is_header = False

        self.rows: list[list[str]] = []
        self.row_cell_is_header: list[list[bool]] = []

        self._current_row: list[str] = []
        self._current_row_hdr: list[bool] = []
        self._cell_parts: list[str] = []

        self._tables_seen = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # noqa: ARG002
        t = tag.lower()
        if t == "table":
            self._tables_seen += 1
            # Only parse the first table in the HTML snippet.
            if self._tables_seen == 1:
                self._in_table = True
            return
        if not self._in_table:
            return
        if t == "tr":
            self._in_tr = True
            self._current_row = []
            self._current_row_hdr = []
            return
        if t in ("td", "th") and self._in_tr:
            self._in_cell = True
            self._cell_is_header = t == "th"
            self._cell_parts = []
            return
        if t == "br" and self._in_cell:
            self._cell_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "table" and self._in_table:
            self._in_table = False
            return
        if not self._in_table:
            return
        if t in ("td", "th") and self._in_cell:
            raw = "".join(self._cell_parts)
            txt = _html_unescape(raw)
            txt = txt.replace("\r", "\n")
            txt = re.sub(r"[ \t\f\v]+", " ", txt)
            txt = re.sub(r"\n\s*\n+", "\n", txt)
            txt = txt.strip()
            self._current_row.append(txt)
            self._current_row_hdr.append(bool(self._cell_is_header))

            self._in_cell = False
            self._cell_is_header = False
            self._cell_parts = []
            return
        if t == "tr" and self._in_tr:
            self._in_tr = False
            # Keep rows with at least one non-empty cell.
            if any(c.strip() for c in self._current_row):
                self.rows.append(self._current_row)
                self.row_cell_is_header.append(self._current_row_hdr)
            self._current_row = []
            self._current_row_hdr = []
            return

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)


def _render_first_html_table_as_markdown(
    html: str,
    *,
    max_total_chars: int = 6000,
    max_rows: int = 40,
    max_cols: int = 12,
    max_cell_chars: int = 120,
) -> tuple[str, dict[str, int]]:
    """Return (markdown_table, meta).

    If no table is found, returns ("", {}).
    """
    if not html or "<table" not in html.lower():
        return "", {}

    p = _HTMLTableParser()
    try:
        p.feed(html)
    except Exception:
        return "", {}

    rows = p.rows or []
    hdr_flags = p.row_cell_is_header or []
    if not rows:
        return "", {}

    # Normalize rectangular shape.
    n_cols = max((len(r) for r in rows), default=0)
    if n_cols <= 0:
        return "", {}
    n_cols = min(int(n_cols), int(max_cols))

    def _clean_cell(s: str) -> str:
        s2 = (s or "").strip()
        s2 = s2.replace("\n", " ").replace("\t", " ")
        s2 = re.sub(r"\s+", " ", s2).strip()
        if len(s2) > int(max_cell_chars):
            s2 = s2[: int(max_cell_chars)].rstrip() + "..."
        # Markdown escaping: keep it minimal.
        s2 = s2.replace("|", "\\|")
        return s2

    rows2: list[list[str]] = []
    hdr2: list[list[bool]] = []
    for i, r in enumerate(rows[:max_rows]):
        rr = ["" for _ in range(n_cols)]
        hh = [False for _ in range(n_cols)]
        for j in range(min(len(r), n_cols)):
            rr[j] = _clean_cell(r[j])
            if i < len(hdr_flags) and j < len(hdr_flags[i]):
                hh[j] = bool(hdr_flags[i][j])
        rows2.append(rr)
        hdr2.append(hh)

    has_header_row = any(hdr2[0]) if hdr2 else False
    if has_header_row:
        header = rows2[0]
        data_rows = rows2[1:]
    else:
        header = [f"col_{i + 1}" for i in range(n_cols)]
        data_rows = rows2

    def _row_line(cols: list[str]) -> str:
        return "| " + " | ".join(cols) + " |"

    md_lines: list[str] = []
    md_lines.append(_row_line(header))
    md_lines.append("| " + " | ".join(["---" for _ in range(n_cols)]) + " |")
    for r in data_rows:
        md_lines.append(_row_line(r))

    md = "\n".join(md_lines).strip() + "\n"
    if len(md) > int(max_total_chars):
        # Truncate by dropping rows from the end until it fits.
        while md_lines and len("\n".join(md_lines).strip() + "\n") > int(
            max_total_chars
        ):
            md_lines.pop()
        md = "\n".join(md_lines).strip() + "\n"

    meta = {
        "rows_total": len(rows),
        "rows_rendered": len(rows2),
        "cols_rendered": n_cols,
        "used_header_row": 1 if has_header_row else 0,
    }
    return md, meta


def make_anchor_id(*, file_id: str, page_number: int, block_id: str) -> str:
    """Create a stable anchor id for citation use.

    Format: "{file_id}::p{page_number}::{block_id}"
    """

    return f"{file_id}::p{int(page_number)}::{block_id}"


def _html_to_text(value: str) -> str:
    """Convert DataLab HTML snippets into readable text (lossy but deterministic)."""
    if not value:
        return ""

    s = value

    def _img_repl(m: re.Match[str]) -> str:
        tag = m.group(0)
        alt = ""
        m_alt = _IMG_ALT_RE.search(tag)
        if m_alt:
            alt = m_alt.group(1).strip()
        if alt:
            return f" [IMAGE: {alt}] "
        return " [IMAGE] "

    s = _IMG_TAG_RE.sub(_img_repl, s)
    s = re.sub(r"</tr\s*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</t[dh]\s*>", "\t", s, flags=re.IGNORECASE)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</p\s*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</h[1-6]\s*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<li\b[^>]*>", "- ", s, flags=re.IGNORECASE)
    s = re.sub(r"</li\s*>", "\n", s, flags=re.IGNORECASE)
    s = _TAG_RE.sub("", s)
    s = s.replace("\r", "\n")
    s = re.sub(r"[ \t\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def _cap(s: str, n: int) -> str:
    if not s:
        return ""
    if n <= 0:
        return ""
    return s if len(s) <= n else s[:n]


def _bbox_valid(b: tuple[float, float, float, float]) -> bool:
    try:
        x0, y0, x1, y1 = (float(b[0]), float(b[1]), float(b[2]), float(b[3]))
    except Exception:
        return False
    # Allow 0..0 boxes (unknown) to count as invalid for pairing purposes.
    if x0 == 0.0 and y0 == 0.0 and x1 == 0.0 and y1 == 0.0:
        return False
    # Some extractions may have inverted coords; treat as invalid.
    return (x1 > x0) and (y1 > y0)


def _caption_match_cost(
    *,
    image_bbox: tuple[float, float, float, float],
    caption_bbox: tuple[float, float, float, float],
) -> float:
    """Lower is better."""
    ix0, iy0, ix1, iy1 = image_bbox
    cx0, cy0, cx1, cy1 = caption_bbox

    # Prefer captions below the image.
    below_gap = cy0 - iy1
    if below_gap >= 0.0:
        vertical_cost = below_gap
        below_bonus = 0.0
    else:
        # If caption is above image, still allow but penalize harder.
        vertical_cost = abs(cy1 - iy0) * 2.0
        below_bonus = 1.0

    # Encourage horizontal alignment (overlap).
    overlap = max(0.0, min(ix1, cx1) - max(ix0, cx0))
    img_w = max(1e-6, ix1 - ix0)
    cap_w = max(1e-6, cx1 - cx0)
    overlap_ratio = overlap / max(img_w, cap_w)
    horizontal_cost = (1.0 - overlap_ratio) * 0.25

    return float(vertical_cost + horizontal_cost + below_bonus)


def _caption_match_cost_table(
    *,
    table_bbox: tuple[float, float, float, float],
    caption_bbox: tuple[float, float, float, float],
) -> float:
    """Lower is better.

    Tables often have captions above the table ("Table 1 ..."), so we prefer above-table captions,
    but still allow below-table if it's the only available option.
    """
    tx0, ty0, tx1, ty1 = table_bbox
    cx0, cy0, cx1, cy1 = caption_bbox

    above_gap = ty0 - cy1
    if above_gap >= 0.0:
        vertical_cost = above_gap
        above_bonus = 0.0
    else:
        # Caption below table: penalize harder but allow.
        vertical_cost = abs(cy0 - ty1) * 2.0
        above_bonus = 1.0

    overlap = max(0.0, min(tx1, cx1) - max(tx0, cx0))
    tab_w = max(1e-6, tx1 - tx0)
    cap_w = max(1e-6, cx1 - cx0)
    overlap_ratio = overlap / max(tab_w, cap_w)
    horizontal_cost = (1.0 - overlap_ratio) * 0.25

    return float(vertical_cost + horizontal_cost + above_bonus)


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
    - backend/scripts/datalab/smoke_query_evidence_blocks_embeddinglist.py (if vendored)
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


def pair_figures_with_nearest_captions_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_caption_chars: int = 4000,
    prefer_same_page: bool = True,
) -> EvidenceLedger:
    """Attach nearest caption blocks to Figure/Picture items.

    Behavior
    - For each EvidenceItem with block_type in {"Figure","Picture"}:
      - scan on-disk DataLab chunks for Caption blocks in the same doc_dirname
      - pick the best caption on the same page (by bbox geometry) when possible
      - if the caption is not already in the ledger, append it as a new EvidenceItem
      - record a relation: {"type":"figure_caption", "figure":"E..", "caption":"E..", ...}

    This is meant to improve academic writing quality:
    - figures without captions are hard to cite precisely
    - captions often contain the "what/why" and numeric details
    """
    if not ledger.items:
        return ledger
    if not datalab_root.exists():
        return ledger

    # Existing anchors for de-dupe.
    anchor_to_item: dict[str, EvidenceItem] = {
        it.anchor_id: it for it in ledger.items if it.anchor_id
    }

    # Decide which doc_dirnames and pages we need captions for.
    needed_pages: dict[str, set[int]] = {}
    figure_items: list[EvidenceItem] = []
    for it in ledger.items:
        if it.block_type in _IMAGE_BLOCK_TYPES and it.doc_dirname:
            figure_items.append(it)
            needed_pages.setdefault(it.doc_dirname, set()).add(int(it.page_number))

    if not figure_items:
        return ledger

    # Load caption candidates per (doc_dirname, page_number).
    #
    # Primary candidates:
    # - block_type == "Caption"
    #
    # Fallback candidates (conservative):
    # - block_type == "Text" and the text *starts* with "Figure 1"/"Fig. S2"/etc.
    captions_by_doc_page: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for doc_dirname, pages in needed_pages.items():
        chunks = datalab_root / doc_dirname / "rag" / "chunks.jsonl"
        if not chunks.exists():
            continue
        try:
            with chunks.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    bt = str(obj.get("block_type") or "").strip()
                    page = obj.get("page")
                    if not isinstance(page, int):
                        continue
                    if prefer_same_page and int(page) not in pages:
                        continue
                    bid = str(obj.get("id") or "").strip()
                    if not bid:
                        continue
                    bbox_v = obj.get("bbox") or [0.0, 0.0, 0.0, 0.0]
                    try:
                        bbox = (
                            float(bbox_v[0]),
                            float(bbox_v[1]),
                            float(bbox_v[2]),
                            float(bbox_v[3]),
                        )
                    except Exception:
                        bbox = (0.0, 0.0, 0.0, 0.0)
                    html = str(obj.get("html") or "")
                    text = _cap(_html_to_text(html), int(max_caption_chars))
                    if not text.strip():
                        continue

                    is_caption = bt == _CAPTION_BLOCK_TYPE
                    is_captionish_text = (bt == "Text") and _looks_like_captionish_text(
                        text, kind="figure"
                    )
                    if not (is_caption or is_captionish_text):
                        continue

                    # Prefer real Caption blocks over heuristically-detected Text captions.
                    penalty = 0.0 if is_caption else 0.15
                    captions_by_doc_page.setdefault(
                        (doc_dirname, int(page)), []
                    ).append(
                        {
                            "block_id": bid,
                            "bbox": bbox,
                            "text": text,
                            "html": html,
                            "block_type": bt,
                            "penalty": penalty,
                        }
                    )
        except Exception:
            continue

    def _next_evidence_id() -> str:
        # Evidence IDs are for the *current ledger output*; stable anchors are anchor_id.
        return f"E{(len(ledger.items) + 1):02d}"

    for fig in figure_items:
        candidates = (
            captions_by_doc_page.get((fig.doc_dirname, int(fig.page_number)), []) or []
        )
        if not candidates:
            continue
        if not _bbox_valid(fig.bbox):
            # If we don't know the figure bbox, just pick the first caption on that page.
            best = min(candidates, key=lambda c: float(c.get("penalty") or 0.0))
        else:
            best = min(
                candidates,
                key=lambda c: (
                    _caption_match_cost(image_bbox=fig.bbox, caption_bbox=c["bbox"])
                    + float(c.get("penalty") or 0.0)
                ),
            )

        caption_block_id = str(best["block_id"])
        caption_anchor_id = make_anchor_id(
            file_id=fig.file_id,
            page_number=int(fig.page_number),
            block_id=caption_block_id,
        )

        caption_item = anchor_to_item.get(caption_anchor_id)
        if caption_item is None:
            caption_item = EvidenceItem(
                evidence_id=_next_evidence_id(),
                anchor_id=caption_anchor_id,
                file_id=fig.file_id,
                doc_id=fig.doc_id,
                doc_dirname=fig.doc_dirname,
                page_number=int(fig.page_number),
                block_id=caption_block_id,
                block_type=str(best.get("block_type") or _CAPTION_BLOCK_TYPE),
                bbox=best.get("bbox") or (0.0, 0.0, 0.0, 0.0),
                score=0.0,
                has_image=False,
                text=str(best.get("text") or ""),
                html=_cap(str(best.get("html") or ""), int(max_caption_chars)),
            )
            ledger.items.append(caption_item)
            anchor_to_item[caption_anchor_id] = caption_item

        ledger.relations.append(
            {
                "type": "figure_caption",
                "strategy": "same_page_nearest_bbox",
                "figure_evidence_id": fig.evidence_id,
                "figure_anchor_id": fig.anchor_id,
                "caption_evidence_id": caption_item.evidence_id,
                "caption_anchor_id": caption_item.anchor_id,
                "caption_block_type": caption_item.block_type,
            }
        )

    return ledger


def pair_tables_with_nearest_captions_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_caption_chars: int = 4000,
    prefer_same_page: bool = True,
) -> EvidenceLedger:
    """Attach nearest caption blocks to Table items (same doc/page)."""
    if not ledger.items:
        return ledger
    if not datalab_root.exists():
        return ledger

    anchor_to_item: dict[str, EvidenceItem] = {
        it.anchor_id: it for it in ledger.items if it.anchor_id
    }

    needed_pages: dict[str, set[int]] = {}
    table_items: list[EvidenceItem] = []
    for it in ledger.items:
        if it.block_type in _TABLE_BLOCK_TYPES and it.doc_dirname:
            table_items.append(it)
            needed_pages.setdefault(it.doc_dirname, set()).add(int(it.page_number))

    if not table_items:
        return ledger

    captions_by_doc_page: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for doc_dirname, pages in needed_pages.items():
        chunks = datalab_root / doc_dirname / "rag" / "chunks.jsonl"
        if not chunks.exists():
            continue
        try:
            with chunks.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    bt = str(obj.get("block_type") or "").strip()
                    page = obj.get("page")
                    if not isinstance(page, int):
                        continue
                    if prefer_same_page and int(page) not in pages:
                        continue
                    bid = str(obj.get("id") or "").strip()
                    if not bid:
                        continue
                    bbox_v = obj.get("bbox") or [0.0, 0.0, 0.0, 0.0]
                    try:
                        bbox = (
                            float(bbox_v[0]),
                            float(bbox_v[1]),
                            float(bbox_v[2]),
                            float(bbox_v[3]),
                        )
                    except Exception:
                        bbox = (0.0, 0.0, 0.0, 0.0)
                    html = str(obj.get("html") or "")
                    text = _cap(_html_to_text(html), int(max_caption_chars))
                    if not text.strip():
                        continue

                    is_caption = bt == _CAPTION_BLOCK_TYPE
                    is_captionish_text = (bt == "Text") and _looks_like_captionish_text(
                        text, kind="table"
                    )
                    if not (is_caption or is_captionish_text):
                        continue

                    penalty = 0.0 if is_caption else 0.15
                    captions_by_doc_page.setdefault(
                        (doc_dirname, int(page)), []
                    ).append(
                        {
                            "block_id": bid,
                            "bbox": bbox,
                            "text": text,
                            "html": html,
                            "block_type": bt,
                            "penalty": penalty,
                        }
                    )
        except Exception:
            continue

    def _next_evidence_id() -> str:
        return f"E{(len(ledger.items) + 1):02d}"

    for tab in table_items:
        candidates = (
            captions_by_doc_page.get((tab.doc_dirname, int(tab.page_number)), []) or []
        )
        if not candidates:
            continue
        if not _bbox_valid(tab.bbox):
            best = min(candidates, key=lambda c: float(c.get("penalty") or 0.0))
        else:
            best = min(
                candidates,
                key=lambda c: (
                    _caption_match_cost_table(
                        table_bbox=tab.bbox, caption_bbox=c["bbox"]
                    )
                    + float(c.get("penalty") or 0.0)
                ),
            )

        caption_block_id = str(best["block_id"])
        caption_anchor_id = make_anchor_id(
            file_id=tab.file_id,
            page_number=int(tab.page_number),
            block_id=caption_block_id,
        )

        caption_item = anchor_to_item.get(caption_anchor_id)
        if caption_item is None:
            caption_item = EvidenceItem(
                evidence_id=_next_evidence_id(),
                anchor_id=caption_anchor_id,
                file_id=tab.file_id,
                doc_id=tab.doc_id,
                doc_dirname=tab.doc_dirname,
                page_number=int(tab.page_number),
                block_id=caption_block_id,
                block_type=str(best.get("block_type") or _CAPTION_BLOCK_TYPE),
                bbox=best.get("bbox") or (0.0, 0.0, 0.0, 0.0),
                score=0.0,
                has_image=False,
                text=str(best.get("text") or ""),
                html=_cap(str(best.get("html") or ""), int(max_caption_chars)),
            )
            ledger.items.append(caption_item)
            anchor_to_item[caption_anchor_id] = caption_item

        ledger.relations.append(
            {
                "type": "table_caption",
                "strategy": "same_page_nearest_bbox",
                "table_evidence_id": tab.evidence_id,
                "table_anchor_id": tab.anchor_id,
                "caption_evidence_id": caption_item.evidence_id,
                "caption_anchor_id": caption_item.anchor_id,
                "caption_block_type": caption_item.block_type,
            }
        )

    return ledger


def hydrate_ledger_from_datalab_root(
    ledger: EvidenceLedger,
    *,
    datalab_root: Path,
    max_text_chars: int = 20000,
    max_html_chars: int = 20000,
) -> EvidenceLedger:
    """Best-effort: replace per-item text/html using on-disk DataLab blocks (chunks.jsonl)."""
    if not ledger.items:
        return ledger
    if not datalab_root.exists():
        return ledger

    wanted: dict[str, set[str]] = {}
    for it in ledger.items:
        if it.doc_dirname and it.block_id:
            wanted.setdefault(it.doc_dirname, set()).add(it.block_id)

    found: dict[tuple[str, str], dict[str, Any]] = {}

    for doc_dirname, block_ids in wanted.items():
        chunks = datalab_root / doc_dirname / "rag" / "chunks.jsonl"
        if not chunks.exists():
            continue
        remaining = set(block_ids)
        try:
            with chunks.open("r", encoding="utf-8") as f:
                for line in f:
                    if not remaining:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    bid = str(obj.get("id") or "").strip()
                    if bid and bid in remaining:
                        found[(doc_dirname, bid)] = obj
                        remaining.remove(bid)
        except Exception:
            continue

    for it in ledger.items:
        key = (it.doc_dirname, it.block_id)
        obj = found.get(key)
        if not obj:
            continue
        html = str(obj.get("html") or "")
        text = _html_to_text(html)
        it.html = _cap(html, int(max_html_chars))
        it.text = _cap(text, int(max_text_chars))

    return ledger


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
