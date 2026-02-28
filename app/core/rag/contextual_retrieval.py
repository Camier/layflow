"""Contextual retrieval: prepend document-level context to each chunk.

Implements Anthropic's contextual retrieval technique which reduces retrieval
failures by ~49% by situating each chunk within its source document before
embedding.

Reference: https://www.anthropic.com/news/contextual-retrieval

Usage::

    gen = ContextualRetrievalGenerator(llm_client)
    chunks = ["Revenue grew 3%.", "Costs fell 2%."]
    full_doc = "ACME Corp Q2 2023 SEC Filing. ..."
    contextualized = await gen.contextualize_chunks(chunks, full_doc, {"title": "ACME Q2"})
    # Each chunk now has a context header prepended before embedding.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.core.logging import logger

# Anthropic's recommended prompt for context generation.
_CONTEXT_PROMPT = """\
<document>
{document_content}
</document>

Here is the chunk we want to situate within the whole document:
<chunk>
{chunk_content}
</chunk>

Please give a short succinct context (under 100 tokens) to situate this chunk \
within the overall document for the purposes of improving search retrieval. \
Identify the document title/source, the section this chunk belongs to, and \
clarify any ambiguous references (e.g. "the company" -> actual company name). \
Answer only with the succinct context and nothing else."""


@dataclass
class ContextualizedChunk:
    """A chunk enriched with document-level context.

    Attributes:
        original_chunk: The raw chunk text before contextualization.
        context_header: The LLM-generated context sentence(s).
        contextualized_content: ``[Context: {header}] {original_chunk}`` --
            this is what should be embedded.
        doc_title: Source document title.
        doc_source: Source document path or identifier.
        section: Section header if known.
        chunk_hash: MD5 of ``original_chunk`` for deduplication.
    """

    original_chunk: str
    context_header: str
    contextualized_content: str
    doc_title: str = ""
    doc_source: str = ""
    section: str = ""
    chunk_hash: str = field(default="")

    def __post_init__(self) -> None:
        if not self.chunk_hash:
            self.chunk_hash = hashlib.md5(self.original_chunk.encode()).hexdigest()


class ContextualRetrievalGenerator:
    """Generate contextual headers for document chunks using an LLM.

    Args:
        llm_client: Any object with ``async generate(prompt, max_tokens, temperature) -> str``.
        cache: Optional dict-like cache (e.g. Redis wrapper) with
               ``async get(key) -> str | None`` and ``async set(key, value, ttl) -> None``.
        max_doc_chars: Truncate full document to this many characters before
                       sending to the LLM (cost control).
        context_max_tokens: Max tokens for the generated context header.
    """

    def __init__(
        self,
        llm_client: Any,
        cache: Any | None = None,
        max_doc_chars: int = 8000,
        context_max_tokens: int = 100,
    ) -> None:
        self._llm = llm_client
        self._cache = cache
        self._max_doc_chars = max_doc_chars
        self._context_max_tokens = context_max_tokens

    def _cache_key(
        self,
        chunk: str,
        full_document: str,
        doc_metadata: dict[str, Any] | None,
    ) -> tuple[str, str]:
        """Return (v2_key, legacy_key) for contextual retrieval cache.

        v2 isolates entries per document context to avoid cross-document
        collisions when chunks share identical text.
        """
        meta = doc_metadata or {}
        doc_excerpt = full_document[: self._max_doc_chars]
        doc_fingerprint = hashlib.sha256(doc_excerpt.encode("utf-8")).hexdigest()
        scope_payload = json.dumps(
            {
                "title": str(meta.get("title", "")),
                "source": str(meta.get("source", "")),
                "section": str(meta.get("section", "")),
                "doc_fingerprint": doc_fingerprint,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(
            f"{scope_payload}\n{chunk}".encode("utf-8")
        ).hexdigest()
        return f"ctx:v2:{digest}", f"ctx:{hashlib.md5(chunk.encode()).hexdigest()}"

    async def generate_context(
        self,
        chunk: str,
        full_document: str,
        doc_metadata: dict[str, Any] | None = None,
    ) -> str:
        """Generate a context header for a single chunk.

        Args:
            chunk: The chunk text to contextualize.
            full_document: The full source document text.
            doc_metadata: Optional metadata (title, source, section).

        Returns:
            A short context string (< 100 tokens) describing the chunk's
            position within the document.
        """
        cache_key, legacy_cache_key = self._cache_key(chunk, full_document, doc_metadata)

        # Check cache first
        if self._cache is not None:
            try:
                cached = await self._cache.get(cache_key)
                if cached:
                    return cached
                # Backward-compatible read path for existing entries.
                legacy_cached = await self._cache.get(legacy_cache_key)
                if legacy_cached:
                    return legacy_cached
            except Exception as exc:
                logger.debug(f"contextual_retrieval: cache get failed: {exc}")

        # Truncate document for cost control
        doc_excerpt = full_document[: self._max_doc_chars]
        if len(full_document) > self._max_doc_chars:
            doc_excerpt += "\n[... document truncated ...]"

        prompt = _CONTEXT_PROMPT.format(
            document_content=doc_excerpt,
            chunk_content=chunk,
        )

        try:
            context = await self._llm.generate(
                prompt=prompt,
                max_tokens=self._context_max_tokens,
                temperature=0.0,
            )
            context = (context or "").strip()
        except Exception as exc:
            logger.warning(f"contextual_retrieval: LLM call failed: {exc}")
            # Graceful degradation: use doc title as minimal context
            meta = doc_metadata or {}
            context = meta.get("title") or meta.get("source") or ""

        # Store in cache (24h TTL -- context is stable)
        if self._cache is not None and context:
            try:
                await self._cache.set(cache_key, context, ttl=86400)
            except Exception as exc:
                logger.debug(f"contextual_retrieval: cache set failed: {exc}")

        return context

    async def contextualize_chunks(
        self,
        chunks: list[str],
        full_document: str,
        doc_metadata: dict[str, Any] | None = None,
    ) -> list[ContextualizedChunk]:
        """Add contextual headers to a list of chunks.

        Args:
            chunks: List of raw chunk texts.
            full_document: The full source document text.
            doc_metadata: Optional dict with keys: title, source, section.

        Returns:
            List of :class:`ContextualizedChunk` objects, one per input chunk.
        """
        meta = doc_metadata or {}
        results: list[ContextualizedChunk] = []

        for chunk in chunks:
            if not chunk.strip():
                continue
            context = await self.generate_context(chunk, full_document, meta)
            contextualized = f"[Context: {context}] {chunk}" if context else chunk
            results.append(
                ContextualizedChunk(
                    original_chunk=chunk,
                    context_header=context,
                    contextualized_content=contextualized,
                    doc_title=meta.get("title", ""),
                    doc_source=meta.get("source", ""),
                    section=meta.get("section", ""),
                )
            )

        logger.debug(
            f"contextual_retrieval: contextualized {len(results)}/{len(chunks)} chunks"
        )
        return results

    async def contextualize_chunks_batch(
        self,
        chunks: list[str],
        full_document: str,
        doc_metadata: dict[str, Any] | None = None,
        concurrency: int = 4,
    ) -> list[ContextualizedChunk]:
        """Concurrent version of :meth:`contextualize_chunks`.

        Processes up to ``concurrency`` chunks in parallel to reduce wall-clock
        time when the LLM supports concurrent requests.
        """
        import asyncio

        if concurrency < 1:
            raise ValueError("concurrency must be >= 1")

        semaphore = asyncio.Semaphore(concurrency)
        meta = doc_metadata or {}

        async def _process(chunk: str) -> ContextualizedChunk | None:
            if not chunk.strip():
                return None
            async with semaphore:
                context = await self.generate_context(chunk, full_document, meta)
            contextualized = f"[Context: {context}] {chunk}" if context else chunk
            return ContextualizedChunk(
                original_chunk=chunk,
                context_header=context,
                contextualized_content=contextualized,
                doc_title=meta.get("title", ""),
                doc_source=meta.get("source", ""),
                section=meta.get("section", ""),
            )

        tasks = [_process(c) for c in chunks]
        raw = await asyncio.gather(*tasks, return_exceptions=True)
        results: list[ContextualizedChunk] = []
        for item in raw:
            if isinstance(item, BaseException):
                logger.warning(f"contextual_retrieval: chunk failed: {item}")
            elif isinstance(item, ContextualizedChunk):
                results.append(item)
        return results
