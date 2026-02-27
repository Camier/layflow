"""Enriched extraction context for thesis RAG pipeline."""

from __future__ import annotations
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.core.logging import logger

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

# Default to the repo-local DataLab extraction corpus. This repo's RAG path treats
# `datalab_extraction/` as the canonical source of page blocks.
REPO_ROOT = Path(__file__).resolve().parents[4]
EXTRACTIONS_DIR = REPO_ROOT / "datalab_extraction"
ID_MAPPING_PATH = DATA_DIR / "id_mapping.json"


@dataclass
class ChunkInfo:
    block_type: str
    text: str
    section: str


@dataclass
class PageContext:
    chunks: list[ChunkInfo] = field(default_factory=list)
    formatted_text: str = ""


class ExtractionContextProvider:
    """Load enriched extraction text per page.

    Builds doc_id-to-dir mapping at init by scanning:
    - DataLab dirs: `normalized.json` contains `doc_id`
    - Legacy dirs: `raw/doc_id.txt` contains `doc_id`
    Uses id_mapping.json for file_id-to-doc_id lookup.
    """

    def __init__(
        self,
        extractions_dir: Path | None = None,
        id_mapping_path: Path | None = None,
    ):
        self._extractions_dir = extractions_dir or EXTRACTIONS_DIR
        self._id_mapping_path = id_mapping_path or ID_MAPPING_PATH
        self._file_id_to_doc_id: dict[str, str] = {}
        self._doc_id_to_dir: dict[str, Path] = {}
        self._init_mappings()

    def _init_mappings(self) -> None:
        """Build file_id-to-doc_id and doc_id-to-dir mappings."""
        if self._id_mapping_path.exists():
            try:
                raw = json.loads(self._id_mapping_path.read_text(encoding="utf-8"))
                for entry in raw:
                    fid = entry.get("file_id", "")
                    did = entry.get("doc_id", "")
                    if fid and did:
                        self._file_id_to_doc_id[fid] = did
                logger.info(
                    "Loaded %d file_id->doc_id mappings", len(self._file_id_to_doc_id)
                )
            except Exception as e:
                logger.warning("Failed to load id_mapping.json: %s", e)

        if not self._extractions_dir.is_dir():
            logger.warning(
                "Extractions dir missing/not a dir: %s", self._extractions_dir
            )
            return

        scanned_dirs = 0
        for subdir in self._extractions_dir.iterdir():
            if not subdir.is_dir():
                continue
            scanned_dirs += 1

            # DataLab extraction format: normalized.json is the join key.
            normalized_path = subdir / "normalized.json"
            if normalized_path.exists():
                try:
                    rec = json.loads(normalized_path.read_text(encoding="utf-8"))
                    doc_id = str((rec or {}).get("doc_id") or "").strip()
                    if doc_id:
                        self._doc_id_to_dir[doc_id] = subdir
                        continue
                except Exception as e:
                    logger.warning("Failed reading %s: %s", normalized_path, e)

            # Legacy format: raw/doc_id.txt.
            doc_id_file = subdir / "raw" / "doc_id.txt"
            if doc_id_file.exists():
                try:
                    doc_id = doc_id_file.read_text(encoding="utf-8").strip()
                    if doc_id:
                        self._doc_id_to_dir[doc_id] = subdir
                except Exception as e:
                    logger.warning("Failed reading %s: %s", doc_id_file, e)

        logger.info(
            "Scanned %d extraction dirs, resolved %d doc_id->dir mappings",
            scanned_dirs,
            len(self._doc_id_to_dir),
        )

    def _resolve_dir(self, file_id: str) -> Path | None:
        doc_id = self._file_id_to_doc_id.get(file_id)
        if not doc_id:
            logger.warning("No doc_id found for file_id=%s", file_id)
            return None
        ext_dir = self._doc_id_to_dir.get(doc_id)
        if not ext_dir:
            logger.warning("No extraction dir found for doc_id=%s", doc_id)
            return None
        return ext_dir

    @staticmethod
    def _strip_html(html: str) -> str:
        text = re.sub(r"<br\s*/?>", "\n", html)
        text = re.sub(r"<[^>]+>", "", text)
        return text.strip()

    def _load_chunks_for_page(self, ext_dir: Path, page_number: int) -> list[ChunkInfo]:
        chunks_path = ext_dir / "rag" / "chunks.jsonl"
        if not chunks_path.exists():
            return []

        header_lookup: dict[str, str] = {}
        all_lines: list[dict] = []
        try:
            for line in chunks_path.read_text(encoding="utf-8").strip().splitlines():
                if not line.strip():
                    continue
                obj = json.loads(line)
                all_lines.append(obj)
                if obj.get("block_type") == "SectionHeader":
                    chunk_id = obj.get("id", "")
                    header_text = self._strip_html(obj.get("html", ""))
                    if chunk_id and header_text:
                        header_lookup[chunk_id] = header_text
        except Exception as e:
            logger.warning("Failed to parse chunks.jsonl in %s: %s", ext_dir, e)
            return []

        result: list[ChunkInfo] = []
        for obj in all_lines:
            if obj.get("page") != page_number:
                continue
            block_type = obj.get("block_type", "")
            text = self._strip_html(obj.get("html", ""))
            if not text:
                continue

            hierarchy = obj.get("section_hierarchy", {})
            section_parts: list[str] = []
            for depth in sorted(
                hierarchy.keys(), key=lambda x: int(x) if x.isdigit() else 0
            ):
                ref_id = hierarchy[depth]
                header_text = header_lookup.get(ref_id, "")
                if header_text:
                    section_parts.append(header_text)
            section = " > ".join(section_parts)

            result.append(ChunkInfo(block_type=block_type, text=text, section=section))
        return result

    def _format_text(self, chunks: list[ChunkInfo]) -> str:
        parts: list[str] = []

        if chunks:
            parts.append("=== Page Content ===")
            current_section = ""
            for chunk in chunks:
                if chunk.section and chunk.section != current_section:
                    current_section = chunk.section
                    parts.append(f"\n[Section: {current_section}]")
                parts.append(chunk.text)

        return "\n".join(parts)

    def get_page_context(self, file_id: str, page_number: int) -> PageContext:
        ext_dir = self._resolve_dir(file_id)
        if ext_dir is None:
            return PageContext()

        chunks = self._load_chunks_for_page(ext_dir, page_number)
        formatted = self._format_text(chunks)

        return PageContext(chunks=chunks, formatted_text=formatted)
