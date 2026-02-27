"""Caching layer for evidence block lookups."""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any, Dict, Optional

from app.core.logging import logger


@dataclass
class CacheStats:
    """Cache statistics for monitoring."""

    hits: int = 0
    misses: int = 0
    evictions: int = 0
    size: int = 0


@dataclass
class EvidenceBlockCache:
    """Thread-safe LRU cache for DataLab evidence block lookups.

    This addresses the performance issue where hydrate_ledger_from_datalab_root
    reads chunks.jsonl files repeatedly without caching.
    """

    max_size: int = 100  # Max cached documents
    ttl_seconds: Optional[int] = 300  # Time-to-live (5 min default)

    _cache: OrderedDict = field(default_factory=OrderedDict, repr=False)
    _timestamps: Dict[str, float] = field(default_factory=dict, repr=False)
    _lock: RLock = field(default_factory=RLock, repr=False)
    _stats: CacheStats = field(default_factory=CacheStats)

    def _make_key(self, datalab_root: Path, doc_dirname: str) -> str:
        """Create cache key from path components."""
        return f"{datalab_root}/{doc_dirname}"

    def _is_expired(self, key: str) -> bool:
        """Check if cache entry is expired."""
        if self.ttl_seconds is None:
            return False
        timestamp = self._timestamps.get(key, 0)
        return (time.time() - timestamp) > self.ttl_seconds

    def _evict_if_needed(self) -> None:
        """Evict oldest entries if cache is full."""
        while len(self._cache) >= self.max_size:
            oldest_key = next(iter(self._cache))
            del self._cache[oldest_key]
            self._timestamps.pop(oldest_key, None)
            self._stats.evictions += 1

    def get_blocks_for_doc(
        self,
        datalab_root: Path,
        doc_dirname: str,
    ) -> Dict[str, Dict[str, Any]]:
        """Get all blocks for a document, using cache if available.

        Args:
            datalab_root: Root directory of DataLab extractions
            doc_dirname: Document directory name

        Returns:
            Mapping of block_id -> block data dict
        """
        key = self._make_key(datalab_root, doc_dirname)

        with self._lock:
            # Check cache
            if key in self._cache and not self._is_expired(key):
                self._stats.hits += 1
                # Move to end (most recently used)
                self._cache.move_to_end(key)
                return self._cache[key]

            self._stats.misses += 1

        # Load from disk (outside lock)
        blocks = self._load_blocks_from_disk(datalab_root, doc_dirname)

        with self._lock:
            self._evict_if_needed()
            self._cache[key] = blocks
            self._timestamps[key] = time.time()
            self._stats.size = len(self._cache)

        return blocks

    def _load_blocks_from_disk(
        self,
        datalab_root: Path,
        doc_dirname: str,
    ) -> Dict[str, Dict[str, Any]]:
        """Load blocks from chunks.jsonl file."""
        blocks: Dict[str, Dict[str, Any]] = {}

        chunks_path = datalab_root / doc_dirname / "chunks.jsonl"
        if not chunks_path.exists():
            return blocks

        try:
            with open(chunks_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        block = json.loads(line)
                        block_id = block.get("block_id", "")
                        if block_id:
                            blocks[block_id] = block
                    except json.JSONDecodeError:
                        continue
        except Exception as e:
            logger.warning(f"Failed to load blocks from {chunks_path}: {e}")

        return blocks

    def get_block(
        self,
        datalab_root: Path,
        doc_dirname: str,
        block_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Get a single block by ID."""
        blocks = self.get_blocks_for_doc(datalab_root, doc_dirname)
        return blocks.get(block_id)

    def invalidate(self, doc_dirname: Optional[str] = None) -> None:
        """Invalidate cache entries.

        Args:
            doc_dirname: If provided, invalidate only this document.
                        If None, invalidate all entries.
        """
        with self._lock:
            if doc_dirname is None:
                self._cache.clear()
                self._timestamps.clear()
            else:
                # Remove entries matching the doc_dirname
                keys_to_remove = [
                    k for k in self._cache if k.endswith(f"/{doc_dirname}")
                ]
                for key in keys_to_remove:
                    del self._cache[key]
                    self._timestamps.pop(key, None)

            self._stats.size = len(self._cache)

    def get_stats(self) -> CacheStats:
        """Return cache statistics."""
        with self._lock:
            return CacheStats(
                hits=self._stats.hits,
                misses=self._stats.misses,
                evictions=self._stats.evictions,
                size=len(self._cache),
            )


# Global singleton for default caching
_default_cache: Optional[EvidenceBlockCache] = None


def get_evidence_cache() -> EvidenceBlockCache:
    """Get or create the default global cache instance."""
    global _default_cache
    if _default_cache is None:
        _default_cache = EvidenceBlockCache()
    return _default_cache
