"""Clean abstraction interfaces for RAG providers.

Compatibility note:
- Runtime/provider implementations should prefer `app.core.rag.providers`.
- This module is kept to avoid breaking older imports while contracts converge.

This module defines the contract layer between the RAG pipeline and its providers.
It follows the Dependency Inversion Principle: high-level modules (ChatService)
should not depend on low-level modules (MilvusVectorSearchProvider); both should
depend on abstractions.

Architecture Principles:
- Protocol-based interfaces for structural subtyping (Python duck typing)
- Optional ABC enforcement for runtime contract validation
- Configuration injection via dataclasses (no global settings access)
- Result types using TypedDict for explicit contract boundaries
- Async-first design for I/O-bound operations

Migration Path:
1. Existing providers already satisfy Protocol contracts structurally
2. Add ABC mixin for runtime validation (optional, recommended for tests)
3. Migrate settings access to config injection
4. Replace `Any` types with explicit Union types or generics

See: ADR-XXX RAG Provider Abstraction Layer
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal, Protocol, TypedDict, TypeVar, runtime_checkable


# =============================================================================
# DOMAIN TYPES - Normalized data structures for provider boundaries
# =============================================================================


class VectorSearchHit(TypedDict, total=False):
    """Normalized hit returned by VectorSearchProvider.

    Required fields are intentionally minimal to support multiple backends.
    Providers should add extra keys when available, but consumers must not
    rely on provider-specific fields without defensive access.

    Design Rationale:
    - base_id: Enables multi-tenant knowledge bases
    - file_id/page_number: Stable document/page identifiers
    - image_id: Optional, for multi-modal retrieval
    - filename: Human-readable label, fallback to file_id
    """

    score: float
    base_id: str
    file_id: str
    page_number: int
    image_id: str | None
    filename: str


class HitAssetInfo(TypedDict, total=False):
    """Normalized metadata/assets for a retrieval hit.

    image_ref:
        Opaque handle that AssetProvider can resolve to bytes/base64.
        Examples:
        - MinIO object key (string)
        - Filesystem path (string)
        - HTTP(S) URL (string)
        - Already-inlined dict {"url": "data:image/png;base64,..."} (pass-through)
    """

    status: Literal["success", "error"]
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
    image_ref: Any  # Opaque handle for AssetProvider


class EvidenceBlockHit(TypedDict, total=False):
    """Normalized hit for block-level evidence retrieval.

    Intended for citation-grade grounding:
    - Figures/Pictures/Tables/Equations + their captions/nearby text
    - Stable anchors: (file_id, page_number, block_id)
    """

    score: float
    file_id: str
    doc_id: str
    doc_dirname: str
    page_number: int
    block_id: str
    block_type: str
    bbox: list[float]  # [x0, y0, x1, y1] normalized page coords
    has_image: bool
    image_filename: str
    image_sha256: str
    text_preview: str
    html_preview: str


class EmbeddingResult(TypedDict, total=False):
    """Normalized embedding result container.

    Supports both dense and sparse embeddings with explicit typing.
    """

    dense_vecs: list[list[float]]  # (n, dim) dense vectors
    sparse_vecs: list[dict[int, float]]  # Sparse {token_id: weight} maps
    model_name: str
    dimension: int


class ProviderStatus(TypedDict):
    """Health/status information for a provider instance."""

    healthy: bool
    message: str
    metadata: dict[str, Any]


# =============================================================================
# CONFIGURATION TYPES - Dependency injection carriers
# =============================================================================


@dataclass(frozen=True)
class EmbeddingConfig:
    """Configuration for embedding providers.

    Using a frozen dataclass ensures:
    - Immutable configuration (no accidental mutation)
    - Hashability for caching
    - Clear documentation of required/optional fields
    """

    endpoint_url: str
    model_name: str = "default"
    timeout_seconds: float = 30.0
    max_batch_size: int = 32
    sparse_endpoint: str | None = None

    # Provider-specific extensions (avoid in favor of explicit fields)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorSearchConfig:
    """Configuration for vector search providers."""

    collection_prefix: str = ""
    default_top_k: int = 10
    metric_type: str = "IP"

    # Connection settings (backend-agnostic where possible)
    connection_uri: str | None = None
    connection_timeout: float = 5.0

    # Provider-specific settings
    index_params: dict[str, Any] = field(default_factory=dict)
    search_params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MetadataConfig:
    """Configuration for metadata providers."""

    data_root: str | None = None
    cache_ttl_seconds: int = 300
    cache_max_size: int = 500

    # JSONL/manifest paths
    manifest_path: str | None = None
    extractions_path: str | None = None


@dataclass(frozen=True)
class AssetConfig:
    """Configuration for asset providers."""

    assets_root: str | None = None
    allowed_schemes: tuple[str, ...] = ("file", "http", "https")
    max_file_size_bytes: int = 50 * 1024 * 1024  # 50 MB
    http_timeout_seconds: float = 30.0


@dataclass(frozen=True)
class EvidenceBlocksConfig:
    """Configuration for evidence block providers."""

    collection_name: str
    metric_type: str = "MAX_SIM_IP"
    prefilter_level: Literal["doc", "page"] = "doc"
    default_top_k: int = 20


# =============================================================================
# PROVIDER CAPABILITIES - Feature detection interface
# =============================================================================


class ProviderCapability(str, Enum):
    """Capabilities that providers may support.

    Use for runtime feature detection and graceful degradation.
    """

    DENSE_EMBEDDINGS = "dense_embeddings"
    SPARSE_EMBEDDINGS = "sparse_embeddings"
    MULTI_VECTOR = "multi_vector"  # ColPali-style multi-vector queries
    BATCH_SEARCH = "batch_search"
    HEALTH_CHECK = "health_check"
    METRICS = "metrics"


# =============================================================================
# PROTOCOL INTERFACES - Structural typing contracts
# =============================================================================


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Protocol for dense/sparse embedding providers.

    Implementations must provide real embeddings from actual services.
    No mocking or stub implementations are permitted.

    Lifecycle:
    - Provider instances should be long-lived (cached at registry level)
    - No explicit initialization required (constructors should be cheap)
    - Connections are established lazily on first use

    Error Handling:
    - Raise exceptions for transient failures (network, timeout)
    - Return empty results for permanent failures (invalid input)
    """

    async def embed_dense_text(self, texts: list[str]) -> EmbeddingResult:
        """Return dense embeddings for the given texts.

        Args:
            texts: List of text strings to embed (non-empty)

        Returns:
            EmbeddingResult with dense_vecs populated

        Raises:
            EmbeddingProviderError: On transient failures
            ValueError: On invalid input (empty list, None values)
        """
        ...

    async def embed_sparse_text(self, texts: list[str]) -> EmbeddingResult:
        """Return sparse embeddings for the given texts.

        Args:
            texts: List of text strings to embed (non-empty)

        Returns:
            EmbeddingResult with sparse_vecs populated

        Raises:
            EmbeddingProviderError: If sparse embeddings not supported
        """
        ...

    def supports_capability(self, capability: ProviderCapability) -> bool:
        """Check if this provider supports a given capability.

        Default implementation returns True for required capabilities.
        """
        ...


@runtime_checkable
class VectorSearchProvider(Protocol):
    """Protocol for vector search providers.

    Implementations must support page-level or patch-level retrieval
    against a named knowledge base (base_id).

    Contract Invariants:
    - base_exists() must be safe to call repeatedly (cache-friendly)
    - search() must return hits in descending score order
    - search() must not raise on empty results (return empty list)
    """

    async def base_exists(self, base_id: str) -> bool:
        """Check if a knowledge base is available for search.

        Args:
            base_id: Knowledge base identifier (may be UUID, collection name, etc.)

        Returns:
            True if the base exists and is searchable, False otherwise

        Note:
            This method should be cheap and cacheable. Implementations
            should avoid expensive operations (e.g., collection loads).
        """
        ...

    async def search(
        self,
        base_id: str,
        data: EmbeddingResult | dict[str, Any],
        top_k: int,
    ) -> list[VectorSearchHit]:
        """Execute vector search against a knowledge base.

        Args:
            base_id: Knowledge base identifier
            data: Query embedding(s) - structure depends on provider
            top_k: Maximum number of results to return

        Returns:
            List of hits sorted by descending score

        Raises:
            VectorSearchProviderError: On transient failures
            BaseNotFoundError: If base_id does not exist
        """
        ...

    def supports_capability(self, capability: ProviderCapability) -> bool:
        """Check if this provider supports a given capability."""
        ...


@runtime_checkable
class MetadataProvider(Protocol):
    """Protocol for metadata and text preview providers.

    Implementations provide:
    - Page text previews for grounding/context
    - Asset information (file paths, image references) for hits

    The separation from VectorSearchProvider enables:
    - Metadata from different sources than vectors (e.g., JSONL vs Milvus)
    - Caching at the metadata level without affecting vector search
    """

    async def get_page_previews(
        self,
        refs: list[tuple[str, str, int]],
    ) -> dict[tuple[str, int], str]:
        """Retrieve text previews for page references.

        Args:
            refs: List of (base_id, file_id, page_number) tuples

        Returns:
            Dict mapping (file_id, page_number) -> preview text

        Note:
            The return key uses (file_id, page_number) for convenience
            in ChatService. The base_id is used internally for routing.
        """
        ...

    async def get_hit_asset_info(
        self,
        hits: list[VectorSearchHit],
    ) -> list[HitAssetInfo]:
        """Resolve asset information for retrieval hits.

        Args:
            hits: List of hits from VectorSearchProvider.search()

        Returns:
            List of HitAssetInfo in same order as input hits

        Contract:
            - Output length must equal input length
            - Each result must have valid 'status' field
            - Errors should be reported via status='error', not exceptions
        """
        ...


@runtime_checkable
class AssetProvider(Protocol):
    """Protocol for binary asset resolution.

    Implementations resolve opaque image_ref values from HitAssetInfo
    into base64-encoded binary data suitable for model input.

    Supported reference types:
    - Filesystem paths (absolute or relative to assets_root)
    - HTTP/HTTPS URLs
    - Object storage keys (MinIO, S3, etc.)
    """

    async def image_ref_to_base64(self, image_ref: Any) -> str | None:
        """Resolve an image reference to base64-encoded data.

        Args:
            image_ref: Opaque reference from HitAssetInfo.image_ref

        Returns:
            Base64-encoded image data (no data URL prefix), or None on failure

        Note:
            This method should not raise exceptions. Return None for:
            - Missing files
            - Invalid references
            - Unsupported reference types
            - Download failures
        """
        ...


@runtime_checkable
class EvidenceBlocksProvider(Protocol):
    """Protocol for block-level evidence retrieval.

    Block-level retrieval provides citation-grade grounding:
    - Figures, tables, equations with captions
    - Text blocks with stable anchors
    - Structured evidence for LLM context

    Safety by Default:
        Implementations must require candidate shortlists (file_ids/pages)
        from a first-stage retriever. Avoid global brute-force MAX_SIM
        over large corpora.
    """

    async def search(
        self,
        *,
        query: str,
        dense_vecs: EmbeddingResult | dict[str, Any],
        candidate_file_ids: list[str],
        candidate_pages: list[tuple[str, int]] | None,
        top_k: int,
    ) -> list[EvidenceBlockHit]:
        """Search for evidence blocks within a candidate set.

        Args:
            query: Original query text (for logging/fallback)
            dense_vecs: Query embedding(s)
            candidate_file_ids: Required list of file IDs to search within
            candidate_pages: Optional page-level filtering
            top_k: Maximum results to return

        Returns:
            List of evidence block hits sorted by descending score

        Raises:
            ValueError: If candidate_file_ids is empty (safety requirement)
        """
        ...


# =============================================================================
# ABSTRACT BASE CLASSES - Runtime contract enforcement (optional)
# =============================================================================


class EmbeddingProviderBase(ABC):
    """Abstract base class for EmbeddingProvider with runtime validation.

    Use this when you want:
    - Explicit subclass relationship (isinstance checks work)
    - IDE autocomplete support
    - Runtime enforcement of method implementation

    Protocol vs ABC:
        Protocol: Structural typing, no inheritance required
        ABC: Nominal typing, explicit inheritance required

    Recommendation: Use Protocol for production, ABC for testing.
    """

    @abstractmethod
    async def embed_dense_text(self, texts: list[str]) -> EmbeddingResult:
        """Return dense embeddings for the given texts."""
        ...

    @abstractmethod
    async def embed_sparse_text(self, texts: list[str]) -> EmbeddingResult:
        """Return sparse embeddings for the given texts."""
        ...

    def supports_capability(self, capability: ProviderCapability) -> bool:
        """Default capability support check."""
        return capability in (
            ProviderCapability.DENSE_EMBEDDINGS,
            ProviderCapability.SPARSE_EMBEDDINGS,
        )


class VectorSearchProviderBase(ABC):
    """Abstract base class for VectorSearchProvider."""

    @abstractmethod
    async def base_exists(self, base_id: str) -> bool:
        """Check if a knowledge base is available for search."""
        ...

    @abstractmethod
    async def search(
        self,
        base_id: str,
        data: EmbeddingResult | dict[str, Any],
        top_k: int,
    ) -> list[VectorSearchHit]:
        """Execute vector search against a knowledge base."""
        ...

    def supports_capability(self, capability: ProviderCapability) -> bool:
        """Default capability support check."""
        return capability in (
            ProviderCapability.MULTI_VECTOR,
            ProviderCapability.BATCH_SEARCH,
        )


class MetadataProviderBase(ABC):
    """Abstract base class for MetadataProvider."""

    @abstractmethod
    async def get_page_previews(
        self,
        refs: list[tuple[str, str, int]],
    ) -> dict[tuple[str, int], str]:
        """Retrieve text previews for page references."""
        ...

    @abstractmethod
    async def get_hit_asset_info(
        self,
        hits: list[VectorSearchHit],
    ) -> list[HitAssetInfo]:
        """Resolve asset information for retrieval hits."""
        ...


class AssetProviderBase(ABC):
    """Abstract base class for AssetProvider."""

    @abstractmethod
    async def image_ref_to_base64(self, image_ref: Any) -> str | None:
        """Resolve an image reference to base64-encoded data."""
        ...


class EvidenceBlocksProviderBase(ABC):
    """Abstract base class for EvidenceBlocksProvider."""

    @abstractmethod
    async def search(
        self,
        *,
        query: str,
        dense_vecs: EmbeddingResult | dict[str, Any],
        candidate_file_ids: list[str],
        candidate_pages: list[tuple[str, int]] | None,
        top_k: int,
    ) -> list[EvidenceBlockHit]:
        """Search for evidence blocks within a candidate set."""
        ...


# =============================================================================
# PROVIDER ERROR TYPES - Structured exception hierarchy
# =============================================================================


class ProviderError(Exception):
    """Base exception for provider-related errors.

    Provides structured error information for logging and debugging.
    """

    def __init__(
        self,
        message: str,
        *,
        provider_type: str | None = None,
        provider_name: str | None = None,
        recoverable: bool = True,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.provider_type = provider_type
        self.provider_name = provider_name
        self.recoverable = recoverable
        self.details = details or {}


class EmbeddingProviderError(ProviderError):
    """Error from an embedding provider."""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("provider_type", "embedding")
        super().__init__(message, **kwargs)


class VectorSearchProviderError(ProviderError):
    """Error from a vector search provider."""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("provider_type", "vector_search")
        super().__init__(message, **kwargs)


class BaseNotFoundError(VectorSearchProviderError):
    """Requested knowledge base does not exist."""

    def __init__(self, base_id: str, **kwargs):
        kwargs.setdefault("recoverable", False)
        super().__init__(f"Knowledge base not found: {base_id}", **kwargs)
        self.base_id = base_id


class MetadataProviderError(ProviderError):
    """Error from a metadata provider."""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("provider_type", "metadata")
        super().__init__(message, **kwargs)


class AssetProviderError(ProviderError):
    """Error from an asset provider."""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("provider_type", "asset")
        super().__init__(message, **kwargs)


class EvidenceBlocksProviderError(ProviderError):
    """Error from an evidence blocks provider."""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("provider_type", "evidence_blocks")
        super().__init__(message, **kwargs)


# =============================================================================
# GENERIC PROVIDER TYPE - For dependency injection containers
# =============================================================================


class ConfigurableProvider(Protocol):
    """Protocol for providers that accept configuration injection.

    Enables dependency injection patterns:
    - Factory functions can create providers with injected config
    - Test fixtures can provide mock configurations
    - Runtime config can be updated without code changes
    """

    def configure(self, config: Any) -> None:
        """Configure the provider with injected settings.

        Should be called once during provider initialization.
        Subsequent calls may update configuration or raise errors.
        """
        ...

    async def health_check(self) -> ProviderStatus:
        """Check if the provider is healthy and ready to serve requests.

        Returns:
            ProviderStatus with healthy=True if operational
        """
        ...


# =============================================================================
# RE-EXPORTS - Backward compatibility with existing imports
# =============================================================================

# These aliases maintain backward compatibility with code importing from providers.py
__all__ = [
    # Domain types
    "VectorSearchHit",
    "HitAssetInfo",
    "EvidenceBlockHit",
    "EmbeddingResult",
    "ProviderStatus",
    # Configuration types
    "EmbeddingConfig",
    "VectorSearchConfig",
    "MetadataConfig",
    "AssetConfig",
    "EvidenceBlocksConfig",
    # Capabilities
    "ProviderCapability",
    # Protocol interfaces
    "EmbeddingProvider",
    "VectorSearchProvider",
    "MetadataProvider",
    "AssetProvider",
    "EvidenceBlocksProvider",
    # Abstract base classes
    "EmbeddingProviderBase",
    "VectorSearchProviderBase",
    "MetadataProviderBase",
    "AssetProviderBase",
    "EvidenceBlocksProviderBase",
    # Error types
    "ProviderError",
    "EmbeddingProviderError",
    "VectorSearchProviderError",
    "BaseNotFoundError",
    "MetadataProviderError",
    "AssetProviderError",
    "EvidenceBlocksProviderError",
    # Generic types
    "ConfigurableProvider",
]
