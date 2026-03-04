"""Provider interfaces for retrieval (embeddings, vector search, metadata, assets).

These abstractions exist to decouple workflows from the default Layra stack
(Milvus/Mongo/MinIO) so the headless workflow runner can operate against:
- external precomputed vectors/embeddings
- structured extraction stores
- Neo4j / APIs
- local filesystem assets

The goal is "real data only": providers must talk to real services/stores and
must not return mocked outputs.
"""

from __future__ import annotations

from typing import Any, Protocol, TypedDict


class VectorSearchHit(TypedDict, total=False):
    """Normalized hit returned by VectorSearchProvider.

    Required fields are intentionally minimal. Providers should add extra keys
    when available, but ChatService must not rely on provider-specific fields.
    """

    score: float
    base_id: str
    file_id: str
    page_number: int
    image_id: str | None
    filename: str


class HitAssetInfo(TypedDict, total=False):
    """Normalized metadata/assets for a hit.

    image_ref:
        Opaque handle that AssetProvider can resolve to bytes/base64.
        Examples:
        - MinIO object key (string)
        - filesystem path (string)
        - HTTP(S) URL (string)
        - already-inlined dict {"url": "data:image/png;base64,..."} (pass-through)
    """

    status: str  # "success" | "error"
    message: str

    knowledge_db_id: str
    file_name: str
    file_id: str
    page_number: int
    image_id: str | None

    # For downstream "file_used" evidence + optional UX links
    file_url: str
    image_url: str

    # For model input image resolution
    image_ref: Any


class EmbeddingProvider(Protocol):
    """Dense/sparse embedding provider (no stubs)."""

    async def embed_dense_text(self, texts: list[str]) -> Any:
        """Return dense embeddings for the given texts (provider-specific shape)."""
        ...

    async def embed_sparse_text(self, texts: list[str]) -> Any:
        """Return sparse embeddings for the given texts (provider-specific shape)."""
        ...


class VectorSearchProvider(Protocol):
    """Vector search provider for page-level/patch-level retrieval."""

    async def base_exists(self, base_id: str) -> bool:
        """Return True if the base is searchable/available."""
        ...

    async def search(
        self, base_id: str, data: Any, top_k: int
    ) -> list[VectorSearchHit]:
        """Run vector search for a given base_id and query embedding payload."""
        ...


class MetadataProvider(Protocol):
    """Provider for text previews and metadata/asset pointers for retrieval hits."""

    async def get_page_previews(
        self, refs: list[tuple[str, str, int]]
    ) -> dict[tuple[str, int], str]:
        """Return text previews for (base_id, file_id, page_number) refs.

        The return key is (file_id, page_number) for ease of use in ChatService.
        If a base_id is needed for disambiguation, the provider may include it in
        its internal lookup and still return the simplified key.
        """
        ...

    async def get_hit_asset_info(
        self, hits: list[VectorSearchHit]
    ) -> list[HitAssetInfo]:
        """Return normalized asset info for each hit (same order as hits)."""
        ...


class AssetProvider(Protocol):
    """Provider for resolving image references to base64 for model input."""

    async def image_ref_to_base64(self, image_ref: Any) -> str | None:
        """Return base64 PNG bytes (no data URL prefix) or None on failure."""
        ...


class EvidenceBlockHit(TypedDict, total=False):
    """Normalized hit returned by an EvidenceBlocksProvider (block-level retrieval).

    This is intended for citation-grade grounding:
    - Figures/Pictures/Tables/Equations + their captions/nearby text
    - Stable anchors: (file_id, page_number, block_id)

    The shape is designed to be directly consumable by:
    - app.retrieval.evidence_ledger.ledger_from_milvus_hits(...)
    """

    score: float
    file_id: str
    doc_id: str
    doc_dirname: str
    page_number: int
    block_id: str
    block_type: str
    bbox: list[float]  # [x0,y0,x1,y1] in normalized page coords when available
    has_image: bool
    image_filename: str
    image_sha256: str
    text_preview: str
    html_preview: str


class EvidenceBlocksProvider(Protocol):
    """Block-level evidence retrieval (tables/figures/equations/paragraphs).

    Providers should be safe-by-default:
    - avoid global brute-force MAX_SIM over very large corpora
    - require a candidate shortlist (file_ids and/or pages) from a first-stage retriever
    """

    async def search(
        self,
        *,
        query: str,
        dense_vecs: Any,
        candidate_file_ids: list[str],
        candidate_pages: list[tuple[str, int]] | None,
        top_k: int,
    ) -> list[EvidenceBlockHit]:
        """Return block-level hits, prefiltered to the candidate set."""
        ...
