"""RAG Proxy Service - FastAPI service that proxies RAG requests to layflow's native providers.

This service exposes an HTTP endpoint at /rag that the workflow expects, while using
layflow's native provider registry (Milvus + model server) for actual retrieval.

Usage:
    PYTHONNOUSERSITE=1 micromamba run -n layflow-ml uvicorn app:app --host 127.0.0.1 --port 8088

Environment Variables:
    MILVUS_URI - Milvus connection URI (default: http://127.0.0.1:19530)
    MODEL_SERVER_URL - Model server URL for embeddings (default: http://127.0.0.1:8005)
    RAG_VECTOR_SEARCH_PROVIDER - Provider type (default: milvus_colpali_patch_maxsim)
    RAG_EVIDENCE_BLOCKS_PROVIDER - Evidence blocks provider (default: milvus_embeddinglist)
    RAG_EVIDENCE_BLOCKS_COLLECTION - Collection name (default: colpali_kanna_128_evidence_blocks_el)
    RAG_BASE_ID_MAP_JSON - JSON mapping of workflow baseId to Milvus collection names
    EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION - Default patch collection name
    RAG_EVIDENCE_BLOCKS_DATALAB_ROOT - Path to DataLab extraction root
    LOG_LEVEL - Logging level (default: INFO)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# Configure paths for layflow imports
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Configure logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("rag_proxy")


# --- Pydantic Models ---

class RAGRequest(BaseModel):
    """Request model for RAG endpoint."""

    mode: str = Field(default="topic", description="Retrieval mode: topic or chapter")
    topic: str = Field(default="", description="Thesis topic string")
    chapter: Optional[dict[str, Any]] = Field(default=None, description="Chapter info (optional)")
    language: str = Field(default="en", description="Response language")
    queries: list[str] = Field(default_factory=list, description="List of search queries")
    top_k: int = Field(default=12, ge=1, le=200, description="Number of results to return")
    requirements: dict[str, Any] = Field(default_factory=dict, description="Additional requirements")

    model_config = {"extra": "ignore"}


class RAGResponse(BaseModel):
    """Response model for RAG endpoint."""

    kb_context: str = Field(default="", description="Formatted context string with snippets")
    evidence: dict[str, Any] = Field(default_factory=dict, description="Evidence ledger with sources and meta")
    ok: bool = Field(default=True, description="Whether the request succeeded")
    error: str = Field(default="", description="Error message if ok=False")


class HealthResponse(BaseModel):
    """Response model for health check."""

    status: str
    milvus_connected: bool
    model_server_connected: bool
    uptime_seconds: float


# --- Configuration ---

@dataclass
class ProxyConfig:
    """Configuration for the RAG proxy."""

    milvus_uri: str = field(default_factory=lambda: os.getenv("MILVUS_URI", "http://127.0.0.1:19530"))
    model_server_url: str = field(default_factory=lambda: os.getenv("MODEL_SERVER_URL", "http://127.0.0.1:8005"))
    vector_search_provider: str = field(
        default_factory=lambda: os.getenv("RAG_VECTOR_SEARCH_PROVIDER", "milvus_colpali_patch_maxsim")
    )
    evidence_blocks_provider: str = field(
        default_factory=lambda: os.getenv("RAG_EVIDENCE_BLOCKS_PROVIDER", "milvus_embeddinglist")
    )
    evidence_blocks_collection: str = field(
        default_factory=lambda: os.getenv(
            "RAG_EVIDENCE_BLOCKS_COLLECTION", "colpali_kanna_128_evidence_blocks_el"
        )
    )
    base_id_map_json: str = field(default_factory=lambda: os.getenv("RAG_BASE_ID_MAP_JSON", ""))
    default_patch_collection: str = field(
        default_factory=lambda: os.getenv("EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION", "colpali_kanna_128")
    )
    datalab_root: str = field(
        default_factory=lambda: os.getenv(
            "RAG_EVIDENCE_BLOCKS_DATALAB_ROOT", "/LAB/@thesis/layflow/datalab_extraction"
        )
    )
    max_query_vecs: int = field(default_factory=lambda: int(os.getenv("RAG_MAX_QUERY_VECS", "48")))
    evidence_blocks_top_k: int = field(default_factory=lambda: int(os.getenv("RAG_EVIDENCE_BLOCKS_TOP_K", "24")))


config = ProxyConfig()

# Track service start time
START_TIME = time.time()


# --- Embedding Client ---

async def get_dense_embeddings(texts: list[str]) -> list[list[float]]:
    """Get dense embeddings from the model server.

    Args:
        texts: List of text strings to embed

    Returns:
        List of embedding vectors (each is a list of floats)

    Raises:
        RuntimeError: If embedding request fails
    """
    if not texts:
        return []

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            response = await client.post(
                f"{config.model_server_url}/embed_text",
                json={"queries": texts},
            )
            response.raise_for_status()
            data = response.json()
            embeddings = data.get("embeddings", [])
            if not embeddings:
                raise RuntimeError("Empty embeddings returned from model server")
            return embeddings
        except httpx.HTTPStatusError as e:
            raise RuntimeError(f"Model server HTTP error: {e.response.status_code} - {e.response.text}") from e
        except httpx.RequestError as e:
            raise RuntimeError(f"Model server connection error: {e}") from e


def _normalize_query_embedding_payload(payload: Any) -> list[list[float]]:
    """Normalize model-server embedding payload into query vectors (2D)."""
    try:
        arr = np.asarray(payload, dtype=np.float32)
    except Exception:
        return []

    if arr.ndim == 1:
        return [arr.tolist()]
    if arr.ndim == 2:
        return [row.tolist() for row in arr]
    return []


def _filter_blocks_to_scope(
    blocks: list[dict[str, Any]],
    file_ids: list[str],
    pages: list[tuple[str, int]] | None = None,
) -> list[dict[str, Any]]:
    """Fail-closed post-filter for evidence blocks.

    This keeps evidence constrained to requested files/pages even when
    backend client-side filter support is unavailable or inconsistent.
    """
    allowed_files = {str(fid).strip() for fid in file_ids if str(fid).strip()}
    if not allowed_files:
        return []

    allowed_pairs: set[tuple[str, int]] = set()
    if pages:
        for fid, pn in pages:
            fid_s = str(fid).strip()
            if not fid_s:
                continue
            try:
                pn_i = int(pn)
            except Exception:
                continue
            allowed_pairs.add((fid_s, pn_i))

    filtered: list[dict[str, Any]] = []
    for block in blocks:
        fid = str(block.get("file_id", "")).strip()
        if fid not in allowed_files:
            continue
        if allowed_pairs:
            try:
                pn_i = int(block.get("page_number", 0))
            except Exception:
                continue
            if (fid, pn_i) not in allowed_pairs:
                continue
        filtered.append(block)
    return filtered


def _public_error_message(exc: Exception, *, fallback: str = "Internal error") -> str:
    """Return a safe, non-leaky error message for API responses."""
    _ = exc
    return fallback


# --- Milvus Search Functions ---

def _parse_base_id_map() -> dict[str, Any]:
    """Parse the base ID mapping JSON."""
    raw = config.base_id_map_json.strip()
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            logger.warning("RAG_BASE_ID_MAP_JSON must be a JSON object")
            return {}
        return {str(k).strip(): v for k, v in obj.items() if str(k).strip()}
    except json.JSONDecodeError as e:
        logger.warning(f"Invalid RAG_BASE_ID_MAP_JSON: {e}")
        return {}


def _resolve_collection(base_id: str) -> str | None:
    """Resolve a workflow baseId to a Milvus collection name."""
    if not base_id:
        return None

    # Try the base_id map first
    base_map = _parse_base_id_map()
    if base_map:
        mapped = base_map.get(base_id)
        if isinstance(mapped, str) and mapped.strip():
            return mapped.strip()
        if isinstance(mapped, dict):
            v = mapped.get("milvus_patch_collection") or mapped.get("milvus_collection")
            if isinstance(v, str) and v.strip():
                return v.strip()

    # Fallback to default patch collection
    if config.default_patch_collection:
        return config.default_patch_collection

    # Last resort: use base_id directly if it looks like a collection name
    if base_id.replace("-", "").replace("_", "").isalnum():
        return base_id

    return None


async def search_evidence_blocks(
    query_vecs: list[list[float]],
    file_ids: list[str],
    pages: list[tuple[str, int]] | None = None,
    top_k: int = 24,
) -> list[dict[str, Any]]:
    """Search the evidence blocks collection using MAX_SIM.

    Args:
        query_vecs: Dense query vectors (multi-vector for ColPali)
        file_ids: List of candidate file IDs to search within
        pages: Optional list of (file_id, page_number) tuples for page-level filtering
        top_k: Number of results to return

    Returns:
        List of evidence block hits with metadata
    """
    if not query_vecs or not file_ids:
        return []

    try:
        from pymilvus import MilvusClient
        from pymilvus.client.embedding_list import EmbeddingList
    except ImportError as e:
        raise RuntimeError("pymilvus>=2.6.0 is required for evidence block search") from e

    client = MilvusClient(uri=config.milvus_uri)

    # Check collection exists
    if not client.has_collection(config.evidence_blocks_collection):
        logger.warning(f"Evidence blocks collection not found: {config.evidence_blocks_collection}")
        return []

    # Build filter expression
    file_ids_quoted = [json.dumps(str(fid)) for fid in file_ids if str(fid).strip()]
    if not file_ids_quoted:
        return []

    if pages:
        # Page-level filtering
        parts = []
        pages_by_file: dict[str, set[int]] = {}
        for fid, pn in pages:
            fid = str(fid).strip()
            if fid:
                pages_by_file.setdefault(fid, set()).add(int(pn))

        for fid in file_ids:
            pns = sorted(pages_by_file.get(fid, set()))
            if not pns:
                parts.append(f'(file_id == {json.dumps(fid)})')
            else:
                pns_str = ', '.join(str(p) for p in pns)
                parts.append(f'(file_id == {json.dumps(fid)} && page_number in [{pns_str}])')

        filter_expr = '(' + ' || '.join(parts) + ')'
    else:
        # Document-level filtering
        filter_expr = f'file_id in [{", ".join(file_ids_quoted)}]'

    # Create EmbeddingList for multi-vector query
    el = EmbeddingList(query_vecs)

    try:
        results = client.search(
            collection_name=config.evidence_blocks_collection,
            data=[el],
            anns_field="patches[vector]",
            limit=top_k,
            filter=filter_expr,
            output_fields=[
                "file_id", "doc_id", "doc_dirname", "page_number", "block_id",
                "block_type", "bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1",
                "has_image", "image_filename", "image_sha256",
                "text_preview", "html_preview",
            ],
            search_params={"metric_type": "MAX_SIM_IP", "params": {"ef": 128}},
        )
    except TypeError:
        # Older client versions don't support filter kwarg
        results = client.search(
            collection_name=config.evidence_blocks_collection,
            data=[el],
            anns_field="patches[vector]",
            limit=top_k,
            output_fields=[
                "file_id", "doc_id", "doc_dirname", "page_number", "block_id",
                "block_type", "bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1",
                "has_image", "image_filename", "image_sha256",
                "text_preview", "html_preview",
            ],
            search_params={"metric_type": "MAX_SIM_IP", "params": {"ef": 128}},
        )

    hits = (results[0] if results else []) or []
    blocks: list[dict[str, Any]] = []
    for h in hits:
        entity = h.get("entity", {})
        blocks.append({
            "score": float(h.get("distance", h.get("score", 0.0))),
            "file_id": str(entity.get("file_id", "")),
            "doc_id": str(entity.get("doc_id", "")),
            "doc_dirname": str(entity.get("doc_dirname", "")),
            "page_number": int(entity.get("page_number", 0)),
            "block_id": str(entity.get("block_id", "")),
            "block_type": str(entity.get("block_type", "")),
            "bbox": [
                float(entity.get("bbox_x0", 0.0)),
                float(entity.get("bbox_y0", 0.0)),
                float(entity.get("bbox_x1", 0.0)),
                float(entity.get("bbox_y1", 0.0)),
            ],
            "has_image": bool(entity.get("has_image", False)),
            "image_filename": str(entity.get("image_filename", "")),
            "image_sha256": str(entity.get("image_sha256", "")),
            "text_preview": str(entity.get("text_preview", "")),
            "html_preview": str(entity.get("html_preview", "")),
        })

    return _filter_blocks_to_scope(blocks, file_ids=file_ids, pages=pages)


async def search_patch_collection(
    query_vecs: list[list[float]],
    base_id: str,
    top_k: int = 50,
) -> list[dict[str, Any]]:
    """Search the patch collection using mean-pooled ANN + MaxSim reranking.

    Args:
        query_vecs: Dense query vectors (multi-vector for ColPali)
        base_id: Workflow base ID to resolve to collection
        top_k: Number of results to return

    Returns:
        List of page-level hits with scores
    """
    if not query_vecs:
        return []

    try:
        from pymilvus import Collection, connections
    except ImportError as e:
        raise RuntimeError("pymilvus is required for patch search") from e

    collection_name = _resolve_collection(base_id)
    if not collection_name:
        logger.warning(f"Could not resolve collection for base_id: {base_id}")
        return []

    # Connect to Milvus
    connections.connect("default", uri=config.milvus_uri)

    try:
        collection = Collection(collection_name)
        collection.load()
    except Exception as e:
        logger.warning(f"Failed to load collection {collection_name}: {e}")
        return []

    # Get schema fields
    schema_fields = {f.name for f in collection.schema.fields}
    vector_field = "vector"
    output_fields = ["file_id", "page_number", "image_id"]
    if "filename" in schema_fields:
        output_fields.append("filename")

    # Compute mean query vector for candidate generation
    q = np.asarray(query_vecs, dtype=np.float32)
    q_mean = np.mean(q, axis=0)

    # Candidate generation via ANN
    candidate_patches = 200
    search_params = {"metric_type": "IP", "params": {"ef": max(128, candidate_patches)}}

    try:
        res = collection.search(
            data=[q_mean.tolist()],
            anns_field=vector_field,
            param=search_params,
            limit=candidate_patches,
            output_fields=output_fields,
        )
    except Exception as e:
        logger.error(f"ANN search failed: {e}")
        return []

    hits0 = res[0] if res else []

    # Extract unique candidate pages
    candidate_pages: list[tuple[str, int]] = []
    seen_pages: set[tuple[str, int]] = set()
    max_pages = 50

    for h in hits0:
        ent = getattr(h, "entity", None)
        if ent is None:
            continue
        file_id = str(ent.get("file_id", ""))
        page_number = int(ent.get("page_number", -1))
        if not file_id or page_number < 0:
            continue
        key = (file_id, page_number)
        if key in seen_pages:
            continue
        seen_pages.add(key)
        candidate_pages.append(key)
        if len(candidate_pages) >= max_pages:
            break

    if not candidate_pages:
        return []

    # MaxSim reranking
    loop = asyncio.get_running_loop()
    max_patches_per_page = 4096

    async def score_page(file_id: str, page_number: int) -> tuple[float, str, int]:
        expr = f'file_id == {json.dumps(file_id)} && page_number == {int(page_number)}'

        def _query():
            return collection.query(
                expr=expr,
                output_fields=[vector_field, "file_id", "page_number"],
                limit=max_patches_per_page,
            )

        rows = await loop.run_in_executor(None, _query)
        vecs = []
        for row in rows or []:
            v = row.get(vector_field)
            if isinstance(v, list) and v:
                vecs.append(v)
            if len(vecs) >= max_patches_per_page:
                break

        if not vecs:
            return (float("-inf"), file_id, int(page_number))

        d = np.asarray(vecs, dtype=np.float32)
        sim = q @ d.T
        score = float(np.max(sim, axis=1).sum())
        return (score, file_id, int(page_number))

    tasks = [score_page(fid, pn) for fid, pn in candidate_pages]
    scored_pages = await asyncio.gather(*tasks, return_exceptions=True)

    scored_ok = []
    for item in scored_pages:
        if isinstance(item, Exception):
            logger.debug(f"MaxSim scoring failed: {item}")
            continue
        scored_ok.append(item)

    scored_ok.sort(key=lambda x: x[0], reverse=True)
    scored_ok = scored_ok[:top_k]

    hits = []
    for score, file_id, page_number in scored_ok:
        if score == float("-inf"):
            continue
        hits.append({
            "score": score,
            "file_id": file_id,
            "page_number": page_number,
        })

    return hits


# --- Evidence Ledger Formatting ---

def format_evidence_ledger(
    query: str,
    blocks: list[dict[str, Any]],
    max_items: int = 20,
    max_text_chars: int = 600,
) -> str:
    """Format evidence blocks into a citation-friendly ledger format.

    Args:
        query: The original query string
        blocks: List of evidence block hits
        max_items: Maximum number of items to include
        max_text_chars: Maximum characters per text snippet

    Returns:
        Formatted evidence ledger string
    """
    if not blocks:
        return ""

    lines = [
        "EVIDENCE_LEDGER v1",
        f"created_at={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f'query={json.dumps(query, ensure_ascii=False)}',
        "citation_format=[E##] (only cite evidence items present in this ledger)",
        "",
    ]

    for i, block in enumerate(blocks[:max_items], start=1):
        evidence_id = f"E{i:02d}"
        file_id = block.get("file_id", "")
        page_number = block.get("page_number", 0)
        block_id = block.get("block_id", "")
        block_type = block.get("block_type", "unknown")
        score = float(block.get("score", 0.0))
        text_preview = str(block.get("text_preview", "") or "")[:max_text_chars]

        anchor_id = f"{file_id}::p{page_number}::{block_id}"

        fields = [
            evidence_id,
            f"score={score:.4f}",
            f"type={block_type}",
            f"file_id={file_id}",
            f"page={page_number}",
            f"anchor_id={anchor_id}",
            f'snippet={json.dumps(text_preview, ensure_ascii=False)}',
        ]

        lines.append(" | ".join(fields))

    return "\n".join(lines) + "\n"


def format_kb_context(
    blocks: list[dict[str, Any]],
    max_items: int = 20,
    max_text_chars: int = 800,
) -> str:
    """Format evidence blocks into a knowledge base context string.

    Args:
        blocks: List of evidence block hits
        max_items: Maximum number of items to include
        max_text_chars: Maximum characters per text snippet

    Returns:
        Formatted context string
    """
    if not blocks:
        return "No relevant evidence found."

    lines = ["# Retrieved Evidence\n"]

    for i, block in enumerate(blocks[:max_items], start=1):
        doc_dirname = block.get("doc_dirname", block.get("file_id", "unknown"))
        page_number = block.get("page_number", 0)
        block_type = block.get("block_type", "unknown")
        score = float(block.get("score", 0.0))
        text_preview = str(block.get("text_preview", "") or "")[:max_text_chars]

        lines.append(f"## [{i}] {doc_dirname} (p.{page_number}) - {block_type}")
        lines.append(f"Score: {score:.4f}")
        if text_preview:
            lines.append(f"```\n{text_preview}\n```")
        lines.append("")

    return "\n".join(lines)


# --- Health Check ---

async def check_milvus_connection() -> bool:
    """Check if Milvus is reachable."""
    try:
        from pymilvus import connections, utility

        connections.connect("health_check", uri=config.milvus_uri, timeout=5.0)
        # Try a simple operation
        utility.list_collections(using="health_check")
        connections.disconnect("health_check")
        return True
    except Exception as e:
        logger.debug(f"Milvus health check failed: {e}")
        return False


async def check_model_server() -> bool:
    """Check if model server is reachable."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{config.model_server_url}/health")
            return response.status_code == 200
    except Exception:
        # Try a simple endpoint
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{config.model_server_url.rstrip('/')}/")
                return response.status_code < 500
        except Exception as e:
            logger.debug(f"Model server health check failed: {e}")
            return False


# --- Application Lifespan ---

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifespan."""
    logger.info(f"RAG Proxy starting with config:")
    logger.info(f"  Milvus URI: {config.milvus_uri}")
    logger.info(f"  Model Server: {config.model_server_url}")
    logger.info(f"  Evidence Blocks Collection: {config.evidence_blocks_collection}")
    logger.info(f"  Default Patch Collection: {config.default_patch_collection}")

    # Warm-up checks (non-blocking)
    milvus_ok = await check_milvus_connection()
    model_ok = await check_model_server()
    logger.info(f"Initial health check: Milvus={'OK' if milvus_ok else 'FAIL'}, ModelServer={'OK' if model_ok else 'FAIL'}")

    yield

    logger.info("RAG Proxy shutting down")


# --- FastAPI Application ---

app = FastAPI(
    title="RAG Proxy Service",
    description="Proxy service that bridges workflow RAG requests to layflow's native providers",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for unhandled errors."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    _ = request
    return JSONResponse(
        status_code=500,
        content={
            "kb_context": "",
            "evidence": {},
            "ok": False,
            "error": _public_error_message(
                exc, fallback="Internal server error"
            ),
        },
    )


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    milvus_ok = await check_milvus_connection()
    model_ok = await check_model_server()
    uptime = time.time() - START_TIME

    status = "healthy" if (milvus_ok and model_ok) else "degraded"

    return HealthResponse(
        status=status,
        milvus_connected=milvus_ok,
        model_server_connected=model_ok,
        uptime_seconds=round(uptime, 2),
    )


@app.post("/rag", response_model=RAGResponse)
async def rag_search(request: RAGRequest):
    """Main RAG endpoint for workflow compatibility.

    Accepts a RAG request with queries and returns formatted context and evidence.
    """
    start_time = time.time()
    logger.info(f"RAG request: mode={request.mode}, queries={len(request.queries)}, top_k={request.top_k}")

    if not request.queries:
        return RAGResponse(
            kb_context="No queries provided.",
            evidence={},
            ok=True,
            error="",
        )

    try:
        # Step 1: Get embeddings for all queries
        logger.debug(f"Getting embeddings for {len(request.queries)} queries...")
        all_embeddings = []
        for query in request.queries:
            embeddings = await get_dense_embeddings([query])
            if embeddings:
                all_embeddings.extend(
                    _normalize_query_embedding_payload(embeddings[0])
                )

        if not all_embeddings:
            return RAGResponse(
                kb_context="Failed to get embeddings from model server.",
                evidence={},
                ok=False,
                error="Embedding service unavailable",
            )

        # Truncate to max query vectors
        query_vecs = all_embeddings[:config.max_query_vecs]
        logger.debug(f"Using {len(query_vecs)} query vectors")

        # Step 2: First-stage retrieval (patch collection)
        # Use first query's topic or a default base_id
        base_id = request.topic or "default"
        logger.debug(f"Searching patch collection for base_id={base_id}")

        page_hits = await search_patch_collection(
            query_vecs=query_vecs,
            base_id=base_id,
            top_k=min(request.top_k * 2, 100),  # Get more for evidence filtering
        )

        if not page_hits:
            logger.warning("No page hits from patch collection search")
            return RAGResponse(
                kb_context="No relevant documents found in knowledge base.",
                evidence={"sources": [], "meta": {"query_count": len(request.queries)}},
                ok=True,
                error="",
            )

        logger.debug(f"Found {len(page_hits)} page hits")

        # Step 3: Second-stage evidence block retrieval
        file_ids = list(set(h["file_id"] for h in page_hits if h.get("file_id")))
        candidate_pages = [(h["file_id"], h["page_number"]) for h in page_hits]

        evidence_blocks = await search_evidence_blocks(
            query_vecs=query_vecs,
            file_ids=file_ids,
            pages=candidate_pages,
            top_k=config.evidence_blocks_top_k,
        )

        logger.debug(f"Found {len(evidence_blocks)} evidence blocks")

        # Step 4: Format outputs
        combined_query = " | ".join(request.queries[:3])  # Use first 3 queries for context

        kb_context = format_kb_context(
            blocks=evidence_blocks,
            max_items=request.top_k,
        )

        evidence_ledger = format_evidence_ledger(
            query=combined_query,
            blocks=evidence_blocks,
            max_items=request.top_k,
        )

        # Build evidence object
        sources = []
        for block in evidence_blocks[:request.top_k]:
            sources.append({
                "file_id": block.get("file_id", ""),
                "doc_dirname": block.get("doc_dirname", ""),
                "page_number": block.get("page_number", 0),
                "block_type": block.get("block_type", ""),
                "block_id": block.get("block_id", ""),
                "score": float(block.get("score", 0.0)),
                "has_image": block.get("has_image", False),
                "text_preview": str(block.get("text_preview", ""))[:500],
            })

        evidence = {
            "sources": sources,
            "meta": {
                "query_count": len(request.queries),
                "page_hits": len(page_hits),
                "evidence_blocks": len(evidence_blocks),
                "collection": config.evidence_blocks_collection,
                "ledger": evidence_ledger,
            },
        }

        elapsed = time.time() - start_time
        logger.info(f"RAG request completed in {elapsed:.2f}s: {len(sources)} sources")

        return RAGResponse(
            kb_context=kb_context,
            evidence=evidence,
            ok=True,
            error="",
        )

    except RuntimeError as e:
        logger.error(f"RAG request failed: {e}")
        return RAGResponse(
            kb_context="",
            evidence={},
            ok=False,
            error=_public_error_message(
                e, fallback="RAG backend unavailable"
            ),
        )
    except Exception as e:
        logger.error(f"Unexpected error in RAG request: {e}", exc_info=True)
        return RAGResponse(
            kb_context="",
            evidence={},
            ok=False,
            error=_public_error_message(e, fallback="Internal error"),
        )


@app.get("/")
async def root():
    """Root endpoint with service info."""
    return {
        "service": "RAG Proxy",
        "version": "1.0.0",
        "endpoints": {
            "/health": "Health check",
            "/rag": "POST - RAG search endpoint",
        },
    }


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("RAG_PROXY_PORT", "8088"))
    host = os.getenv("RAG_PROXY_HOST", "127.0.0.1")

    uvicorn.run(
        "app:app",
        host=host,
        port=port,
        reload=False,
        log_level=LOG_LEVEL.lower(),
    )
