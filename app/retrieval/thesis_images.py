"""PDF page → base64 data URI rendering for thesis RAG pipeline."""

from __future__ import annotations

import asyncio
import base64
import io
from pathlib import Path

from app.core.logging import logger
from app.core.config import settings


def _default_thesis_pdf_dir() -> Path:
    """Resolve the thesis PDF directory.

    Preference:
    1) settings.external_data_root (layflow external-data layout: <root>/pdfs/)
    2) backend/data/pdfs/ (repository default layout)
    """
    external_root = (getattr(settings, "external_data_root", "") or "").strip()
    if external_root:
        return Path(external_root) / "pdfs"

    # backend/app/retrieval/thesis_images.py -> backend/data/pdfs
    return Path(__file__).resolve().parents[2] / "data" / "pdfs"


def _resolve_pdf_path(file_id: str) -> Path | None:
    """Resolve a thesis PDF path from a `file_id` (expected to match the PDF stem)."""
    if not file_id:
        return None
    if any(sep in file_id for sep in ("/", "\\", "\x00")) or ".." in file_id:
        return None

    pdf_dir = _default_thesis_pdf_dir()
    if not pdf_dir.exists():
        return None

    candidate_names: list[str] = []
    if file_id.lower().endswith(".pdf"):
        candidate_names.append(file_id)
    candidate_names.append(f"{file_id}.pdf")
    candidate_names.append(f"{file_id}.PDF")

    for name in candidate_names:
        p = pdf_dir / name
        if p.exists() and p.is_file():
            return p

    # Fallback: match by stem only
    for p in pdf_dir.glob("*.pdf"):
        if p.stem == file_id:
            return p
    for p in pdf_dir.glob("*.PDF"):
        if p.stem == file_id:
            return p

    return None


def render_single_page_base64(
    file_id: str, page_number: int, dpi: int = 150
) -> str | None:
    """Render a single PDF page as a base64 data URI.

    Args:
        file_id: Thesis file_id (PDF stem, matching backend/data/pdfs/).
        page_number: 1-based page number.
        dpi: Render resolution (default 150).

    Returns:
        ``data:image/png;base64,...`` string, or ``None`` on any failure.
    """
    pdf_path = _resolve_pdf_path(file_id)
    if pdf_path is None:
        return None

    try:
        from pdf2image import convert_from_path
    except Exception:
        logger.warning("pdf2image is unavailable")
        return None

    try:
        images = convert_from_path(
            str(pdf_path),
            dpi=int(dpi),
            first_page=int(page_number),
            last_page=int(page_number),
            fmt="png",
            thread_count=1,
        )
    except Exception as e:
        logger.warning(
            "Failed to render page (file_id=%s page=%s): %s",
            file_id,
            page_number,
            e,
        )
        return None

    if not images:
        logger.warning("No image returned for file_id=%s page=%s", file_id, page_number)
        return None

    buf = io.BytesIO()
    images[0].save(buf, format="PNG", optimize=True)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


async def render_pages_as_base64(
    pages: list[tuple[str, int]], dpi: int = 150
) -> dict[tuple[str, int], str]:
    """Render multiple PDF pages concurrently, returning base64 data URIs.

    Args:
        pages: List of ``(file_id, page_number)`` tuples (duplicates are
            deduplicated automatically).
        dpi: Render resolution (default 150).

    Returns:
        Dict mapping ``(file_id, page_number)`` to ``data:image/png;base64,...``.
        Failed or missing pages are silently omitted.
    """
    unique_pages = list(dict.fromkeys(pages))  # preserve order, dedup
    if not unique_pages:
        return {}

    # Group by file_id for potential future per-file optimisation; for now we
    # simply fan out one task per unique (file_id, page_number).
    loop = asyncio.get_running_loop()

    async def _render(
        file_id: str, page_number: int
    ) -> tuple[tuple[str, int], str | None]:
        result = await loop.run_in_executor(
            None, render_single_page_base64, file_id, page_number, dpi
        )
        return (file_id, page_number), result

    tasks = [_render(fid, pn) for fid, pn in unique_pages]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    out: dict[tuple[str, int], str] = {}
    for item in results:
        if isinstance(item, BaseException):
            continue
        key, data_uri = item
        if data_uri is not None:
            out[key] = data_uri

    return out
