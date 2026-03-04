"""RAG provider interfaces, types, and registry.

This module provides the abstraction layer between the ChatService and
concrete RAG implementations (Milvus, MinIO, filesystem, etc.).

Usage:
    from app.core.rag import (
        VectorSearchHit,
        VectorSearchProvider,
        get_vector_search_provider,
        VectorSearchProviderType,
    )

    provider = get_vector_search_provider()
    results = await provider.search(base_id="kb", data=query_embedding, top_k=10)
"""

from app.core.rag.providers import (
    AssetProvider,
    EmbeddingProvider,
    EvidenceBlocksProvider,
    EvidenceBlockHit,
    HitAssetInfo,
    MetadataProvider,
    VectorSearchHit,
    VectorSearchProvider,
)
from app.core.rag.provider_types import (
    AssetProviderType,
    EmbeddingProviderType,
    EvidenceBlocksProviderType,
    MetadataProviderType,
    VectorSearchProviderType,
)
from app.core.rag.provider_registry import (
    get_embedding_provider,
    get_vector_search_provider,
    get_metadata_provider,
    get_asset_provider,
    get_evidence_blocks_provider,
    reset_provider_cache,
)

__all__ = [
    # Provider protocols
    "AssetProvider",
    "EmbeddingProvider",
    "EvidenceBlocksProvider",
    "EvidenceBlockHit",
    "HitAssetInfo",
    "MetadataProvider",
    "VectorSearchHit",
    "VectorSearchProvider",
    # Provider type enums
    "AssetProviderType",
    "EmbeddingProviderType",
    "EvidenceBlocksProviderType",
    "MetadataProviderType",
    "VectorSearchProviderType",
    # Registry functions
    "get_embedding_provider",
    "get_vector_search_provider",
    "get_metadata_provider",
    "get_asset_provider",
    "get_evidence_blocks_provider",
    "reset_provider_cache",
]
