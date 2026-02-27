"""HTML parsing and conversion utilities for evidence items.

This module provides stdlib-only HTML table parsing and text conversion
to make evidence blocks usable for citation-grade writing.
"""

from __future__ import annotations

import re
from html import unescape as _html_unescape
from html.parser import HTMLParser
from typing import Any


# Regex patterns for HTML processing
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", flags=re.IGNORECASE)
_IMG_ALT_RE = re.compile(r"\balt\s*=\s*\"([^\"]{0,2000})\"", flags=re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_MATH_TAG_RE = re.compile(r"(<math\b.*?</math>)", flags=re.IGNORECASE | re.DOTALL)


def _cap(s: str, n: int) -> str:
    """Cap a string to n characters."""
    if not s:
        return ""
    if n <= 0:
        return ""
    return s if len(s) <= n else s[:n]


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


__all__ = [
    "_HTMLTableParser",
    "_render_first_html_table_as_markdown",
    "_html_to_text",
    "_cap",
    "_extract_first_math_tag",
]
