"""RAG Adapter for Workflow Code Nodes.

This module provides a reusable Python function that wraps layflow's native RAG
providers for use in workflow code nodes. It enables direct access to Milvus
vector search and evidence block retrieval without requiring an external HTTP
service.

Usage in Code Node:
    def main(inputs):
        from app.engines.rag_adapter import rag_retrieve_native

        result = rag_retrieve_native(
            queries=["machine learning fairness", "algorithmic bias"],
            top_k=10,
            language="en",
            mode="topic"
        )

        # Access results
        print(result["kb_context"])  # Formatted context string
        print(result["evidence"])    # Structured evidence dict
        print(result["rag_ok"])      # Success flag
        return result

Environment Variables Required:
    MILVUS_URI - Milvus connection URI (default: http://127.0.0.1:19530)
    MODEL_SERVER_URL - ColQwen embedding server URL (default: http://127.0.0.1:8005)
    RAG_VECTOR_SEARCH_PROVIDER - Set to "milvus_colpali_patch_maxsim"
    RAG_EVIDENCE_BLOCKS_PROVIDER - Set to "milvus_embeddinglist"
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, cast

from app.core.config import settings
from app.core.logging import logger
from app.core.embeddings import normalize_multivector, downsample_multivector
from app.core.rag.provider_registry import (
    get_embedding_provider,
    get_evidence_blocks_provider,
    get_vector_search_provider,
)
from app.core.rag.interfaces import (
    VectorSearchHit,
    EvidenceBlockHit,
)
from app.retrieval.evidence_ledger import (
    format_ledger_for_prompt,
    hydrate_ledger_from_datalab_root,
    ledger_from_milvus_hits,
    pair_figures_with_nearest_captions_from_datalab_root,
    pair_tables_with_nearest_captions_from_datalab_root,
)


def _get_event_loop() -> asyncio.AbstractEventLoop:
    """Get or create an event loop for async operations.

    In workflow code nodes, we may not have a running event loop.
    This helper creates one if needed.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop


async def _embed_queries(queries: list[str]) -> list[list[float]]:
    """Embed a list of queries using the configured embedding provider.

    Args:
        queries: List of query strings to embed.

    Returns:
        List of multivector embeddings (normalized and downsampled).
    """
    if not queries:
        return []

    embedding_provider = get_embedding_provider()

    # Get dense embeddings
    raw_embeddings = await embedding_provider.embed_dense_text(queries)

    # Normalize to multivector format
    query_vecs = normalize_multivector(raw_embeddings)

    # Downsample if needed
    max_vecs = getattr(settings, "rag_max_query_vecs", 32)
    query_vecs = downsample_multivector(query_vecs, max_vecs)

    return query_vecs


async def _search_vector_store(
    base_id: str,
    query_vecs: list[list[float]],
    top_k: int,
) -> list[VectorSearchHit]:
    """Search the vector store for relevant pages.

    Args:
        base_id: Knowledge base identifier (Milvus collection mapping).
        query_vecs: Query multivectors.
        top_k: Number of results to return.

    Returns:
        List of VectorSearchHit dicts.
    """
    if not base_id or not query_vecs:
        return []

    vector_search_provider = get_vector_search_provider()

    # Check if base exists
    if not await vector_search_provider.base_exists(base_id):
        logger.warning(f"rag_adapter: base_id '{base_id}' not found")
        return []

    # Search
    hits = await vector_search_provider.search(
        base_id=base_id,
        data=query_vecs,
        top_k=top_k,
    )

    return hits or []


async def _search_evidence_blocks(
    query: str,
    query_vecs: list[list[float]],
    candidate_file_ids: list[str],
    candidate_pages: list[tuple[str, int]] | None,
    top_k: int,
) -> list[EvidenceBlockHit]:
    """Search for citation-grade evidence blocks.

    Args:
        query: Original query string.
        query_vecs: Query multivectors.
        candidate_file_ids: Pre-filtered file IDs from first-stage retrieval.
        candidate_pages: Optional page-level candidates.
        top_k: Number of blocks to return.

    Returns:
        List of EvidenceBlockHit dicts.
    """
    if not candidate_file_ids or not query_vecs:
        return []

    try:
        evidence_provider = get_evidence_blocks_provider()
        hits = await evidence_provider.search(
            query=query,
            dense_vecs=query_vecs,
            candidate_file_ids=candidate_file_ids,
            candidate_pages=candidate_pages,
            top_k=top_k,
        )
        return hits or []
    except Exception as e:
        logger.debug(f"rag_adapter: evidence blocks search failed: {e}")
        return []


def _format_kb_context_from_hits(
    hits: list[dict[str, Any]],
    max_items: int = 20,
    max_text_chars: int = 600,
) -> str:
    """Format hits as a simple KB context string.

    This is a fallback formatter when evidence ledger is not available.

    Args:
        hits: List of evidence block hits.
        max_items: Maximum items to include.
        max_text_chars: Maximum characters per text snippet.

    Returns:
        Formatted context string.
    """
    if not hits:
        return ""

    lines = ["KB_CONTEXT", ""]
    lines.append(f"total_hits: {len(hits)}")
    lines.append("citation_format: [E##]")
    lines.append("")

    for i, hit in enumerate(hits[:max_items], start=1):
        evidence_id = f"E{i:02d}"
        file_id = str(hit.get("file_id", "unknown"))
        page = hit.get("page_number", 0)
        block_type = hit.get("block_type", "Text")
        text = str(hit.get("text_preview", ""))[:max_text_chars]

        line = f"{evidence_id} | type={block_type} | file={file_id} | page={page} | snippet={json.dumps(text, ensure_ascii=False)}"
        lines.append(line)

    return "\n".join(lines) + "\n"


def _format_evidence_sources(
    hits: list[dict[str, Any]],
) -> dict[str, Any]:
    """Format hits as structured evidence sources.

    Args:
        hits: List of evidence block hits.

    Returns:
        Dict with 'sources' list containing structured evidence items.
    """
    sources = []

    for i, hit in enumerate(hits, start=1):
        source = {
            "source_id": f"E{i:02d}",
            "kind": str(hit.get("block_type", "Text")),
            "title": str(hit.get("doc_dirname", hit.get("file_id", "unknown"))),
            "snippet": str(hit.get("text_preview", ""))[:500],
            "doc_id": str(hit.get("doc_id", "")),
            "file_id": str(hit.get("file_id", "")),
            "page": int(hit.get("page_number", 0)),
            "score": float(hit.get("score", 0.0)),
            "anchor_id": f"{hit.get('file_id', '')}::p{hit.get('page_number', 0)}::{hit.get('block_id', '')}",
        }
        sources.append(source)

    return {"sources": sources}


async def _rag_retrieve_native_async(
    queries: list[str],
    base_id: str,
    top_k: int = 10,
    language: str = "en",
    mode: str = "topic",
    use_evidence_blocks: bool = True,
) -> dict[str, Any]:
    """Async implementation of rag_retrieve_native.

    Args:
        queries: List of query strings.
        base_id: Knowledge base identifier.
        top_k: Number of results per query.
        language: Query language (en, fr, etc.).
        mode: Retrieval mode - "topic" (broad) or "chapter" (focused).
        use_evidence_blocks: Whether to use block-level evidence retrieval.

    Returns:
        Dict with kb_context, evidence, rag_ok, rag_error.
    """
    t0 = time.perf_counter()
    rag_error = ""
    rag_ok = False
    kb_context = ""
    evidence = {"sources": []}
    all_hits: list[VectorSearchHit] | list[EvidenceBlockHit] = []

    if not queries:
        rag_error = "No queries provided"
        return {
            "kb_context": kb_context,
            "evidence": evidence,
            "rag_ok": False,
            "rag_error": rag_error,
        }

    if not base_id:
        rag_error = "No base_id configured"
        return {
            "kb_context": kb_context,
            "evidence": evidence,
            "rag_ok": False,
            "rag_error": rag_error,
        }

    try:
        # Step 1: Embed queries
        query_vecs = await _embed_queries(queries)

        if not query_vecs:
            rag_error = "Failed to embed queries"
            return {
                "kb_context": kb_context,
                "evidence": evidence,
                "rag_ok": False,
                "rag_error": rag_error,
            }

        # Step 2: First-stage retrieval (page-level)
        page_hits = await _search_vector_store(
            base_id=base_id,
            query_vecs=query_vecs,
            top_k=top_k * 2,  # Get more for reranking
        )

        if not page_hits:
            rag_error = "No page hits found"
            return {
                "kb_context": kb_context,
                "evidence": evidence,
                "rag_ok": False,
                "rag_error": rag_error,
            }

        # Extract candidate file IDs for evidence block retrieval
        candidate_file_ids = list(
            {str(h.get("file_id", "")) for h in page_hits if h.get("file_id")}
        )

        # Step 3: Second-stage retrieval (block-level evidence)
        if use_evidence_blocks and candidate_file_ids:
            # Determine prefilter level from settings
            prefilter_level = (
                str(getattr(settings, "rag_evidence_blocks_prefilter_level", "doc"))
                .strip()
                .lower()
            )

            candidate_pages = None
            if prefilter_level == "page":
                candidate_pages = list(
                    {
                        (str(h.get("file_id", "")), int(h.get("page_number", 0)))
                        for h in page_hits
                        if h.get("file_id") and h.get("page_number") is not None
                    }
                )

            block_hits = await _search_evidence_blocks(
                query=" ".join(queries),  # Combined query for block search
                query_vecs=query_vecs,
                candidate_file_ids=candidate_file_ids,
                candidate_pages=candidate_pages,
                top_k=top_k,
            )

            if block_hits:
                all_hits = block_hits
            else:
                # Fallback to page hits if no block hits
                all_hits = page_hits[:top_k]
        else:
            all_hits = page_hits[:top_k]

        # Step 4: Format output
        if all_hits:
            # Try evidence ledger formatting with DataLab hydration
            try:
                datalab_root = Path(
                    getattr(
                        settings,
                        "rag_evidence_blocks_datalab_root",
                        "datalab_extraction",
                    )
                )

                ledger = ledger_from_milvus_hits(
                    query=" | ".join(queries),
                    hits=cast(list[dict[str, Any]], all_hits),
                    max_items=min(50, top_k * 2),
                )

                # Hydrate from DataLab if available
                if datalab_root.exists():
                    hydrate_ledger_from_datalab_root(
                        ledger,
                        datalab_root=datalab_root,
                        max_text_chars=2400,
                        max_html_chars=4000,
                    )
                    pair_figures_with_nearest_captions_from_datalab_root(
                        ledger, datalab_root=datalab_root
                    )
                    pair_tables_with_nearest_captions_from_datalab_root(
                        ledger, datalab_root=datalab_root
                    )

                kb_context = format_ledger_for_prompt(
                    ledger,
                    max_items=top_k,
                    max_text_chars=600,
                )

                # Build evidence from ledger items
                evidence = {"sources": []}
                for item in ledger.items[:top_k]:
                    evidence["sources"].append(
                        {
                            "source_id": item.evidence_id,
                            "kind": item.block_type,
                            "title": item.doc_dirname or item.file_id,
                            "snippet": item.text[:500] if item.text else "",
                            "doc_id": item.doc_id,
                            "file_id": item.file_id,
                            "page": item.page_number,
                            "score": item.score,
                            "anchor_id": item.anchor_id,
                        }
                    )

                rag_ok = True

            except Exception as e:
                logger.debug(f"rag_adapter: evidence ledger formatting failed: {e}")
                # Fallback to simple formatting
                kb_context = _format_kb_context_from_hits(cast(list[dict[str, Any]], all_hits), max_items=top_k)
                evidence = _format_evidence_sources(cast(list[dict[str, Any]], all_hits))
                rag_ok = True
        else:
            rag_error = "No hits after retrieval"

    except Exception as e:
        rag_error = f"RAG retrieval error: {e}"
        logger.error(f"rag_adapter: {rag_error}")

    elapsed = time.perf_counter() - t0
    logger.info(
        f"rag_adapter: completed in {elapsed:.2f}s, hits={len(all_hits)}, ok={rag_ok}"
    )

    return {
        "kb_context": kb_context,
        "evidence": evidence,
        "rag_ok": rag_ok,
        "rag_error": rag_error,
    }


def rag_retrieve_native(
    queries: list[str],
    top_k: int = 10,
    language: str = "en",
    mode: str = "topic",
    base_id: str | None = None,
) -> dict[str, Any]:
    """Native RAG retrieval for workflow code nodes.

    This function wraps layflow's native RAG providers to enable direct
    access to Milvus vector search and evidence block retrieval from
    within workflow code nodes, without requiring an external HTTP service.

    Args:
        queries: List of query strings to search for.
        top_k: Number of results to return (default: 10).
        language: Query language code (default: "en"). Used for potential
                  language-specific processing.
        mode: Retrieval mode:
              - "topic": Broad retrieval for topic exploration
              - "chapter": Focused retrieval for chapter writing
        base_id: Optional knowledge base identifier. If not provided, uses
                 the default from settings (RAG_BASE_ID or first base in map).

    Returns:
        Dict with the following keys:
        - kb_context: Formatted string with source snippets for LLM context
        - evidence: Dict with 'sources' list containing structured evidence:
            [{source_id, kind, title, snippet, doc_id, file_id, page, score, anchor_id}]
        - rag_ok: Boolean indicating successful retrieval
        - rag_error: Error message if rag_ok is False

    Example usage in a workflow code node:
        def main(inputs):
            from app.engines.rag_adapter import rag_retrieve_native

            topic = inputs.get("thesis_topic", "")

            result = rag_retrieve_native(
                queries=[f"background on {topic}", f"related work for {topic}"],
                top_k=15,
                language="en",
                mode="topic",
            )

            if result["rag_ok"]:
                print(f"Found {len(result['evidence']['sources'])} sources")
                return {"kb_context": result["kb_context"]}
            else:
                print(f"RAG failed: {result['rag_error']}")
                return {"kb_context": ""}

    Note:
        This function requires the following environment to be configured:
        - MILVUS_URI pointing to a running Milvus instance
        - MODEL_SERVER_URL pointing to the ColQwen embedding server
        - Proper RAG_VECTOR_SEARCH_PROVIDER and RAG_EVIDENCE_BLOCKS_PROVIDER settings
    """
    # Resolve base_id from settings if not provided
    if base_id is None:
        # Try to get from settings
        base_id = getattr(settings, "rag_default_base_id", None)

        # Try first key from base_id_map if available
        if not base_id:
            base_map_json = getattr(settings, "rag_base_id_map_json", "") or ""
            if base_map_json:
                try:
                    base_map = json.loads(base_map_json)
                    if isinstance(base_map, dict) and base_map:
                        base_id = next(iter(base_map.keys()))
                except Exception:
                    pass

        # Last resort: use a known default
        if not base_id:
            base_id = getattr(settings, "external_milvus_colpali_patch_collection", "")

    # Get or create event loop
    loop = _get_event_loop()

    # Run async retrieval
    coro = _rag_retrieve_native_async(
        queries=queries,
        base_id=base_id or "",
        top_k=top_k,
        language=language,
        mode=mode,
        use_evidence_blocks=True,
    )

    try:
        # Check if we're already in an async context
        if loop.is_running():
            # Create a new loop in a thread for sync wrapper
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(asyncio.run, coro)
                return future.result()
        else:
            # Run directly in the current loop
            return loop.run_until_complete(coro)
    except RuntimeError:
        # Fallback: create new loop and run
        return asyncio.run(coro)


def rag_retrieve_for_subsection(
    subsection: dict[str, Any],
    top_k: int = 10,
    language: str = "en",
    base_id: str | None = None,
) -> dict[str, Any]:
    """Convenience wrapper for subsection-level RAG retrieval.

    This function extracts kb_queries from a subsection dict and performs
    RAG retrieval, returning formatted context suitable for writing.

    Args:
        subsection: Subsection dict with 'kb_queries', 'title', 'objective', etc.
        top_k: Number of results per subsection.
        language: Query language.
        base_id: Knowledge base identifier.

    Returns:
        Same as rag_retrieve_native, with additional 'subsection_id' key.

    Example:
        def main(inputs):
            from app.engines.rag_adapter import rag_retrieve_for_subsection

            subsection = inputs.get("subsection", {})
            result = rag_retrieve_for_subsection(subsection, top_k=10)

            return {
                "subsection_id": subsection.get("subsection_id"),
                "kb_context": result["kb_context"],
                "evidence": result["evidence"],
                "rag_ok": result["rag_ok"],
            }
    """
    subsection_id = subsection.get("subsection_id", "unknown")
    title = subsection.get("title", "")
    objective = subsection.get("objective", "")
    kb_queries = subsection.get("kb_queries", [])

    # Build queries from subsection info
    queries = list(kb_queries) if kb_queries else []

    # Add title-based query if no explicit queries
    if not queries and title:
        queries.append(f"{title}: {objective}" if objective else title)

    # Add objective-based query
    if objective and objective not in queries:
        queries.append(objective)

    result = rag_retrieve_native(
        queries=queries,
        top_k=top_k,
        language=language,
        mode="chapter",
        base_id=base_id,
    )

    result["subsection_id"] = subsection_id
    return result


def format_sources_for_display(evidence: dict[str, Any]) -> str:
    """Format evidence sources for human-readable display.

    Args:
        evidence: Evidence dict with 'sources' list.

    Returns:
        Formatted string for display.
    """
    sources = evidence.get("sources", [])
    if not sources:
        return "No sources found."

    lines = [f"Found {len(sources)} sources:", ""]
    for src in sources:
        lines.append(f"  [{src.get('source_id', '?')}] {src.get('title', 'unknown')}")
        lines.append(f"      type: {src.get('kind', 'unknown')}")
        lines.append(f"      file: {src.get('file_id', '?')} p.{src.get('page', '?')}")
        lines.append(f"      score: {src.get('score', 0):.4f}")
        snippet = src.get("snippet", "")[:100]
        if snippet:
            lines.append(f"      snippet: {snippet}...")
        lines.append("")

    return "\n".join(lines)
