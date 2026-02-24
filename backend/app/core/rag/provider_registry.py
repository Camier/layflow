"""Provider registry for retrieval seams.

This is the only module ChatService should import directly for providers.
Implementations are imported lazily to keep import-time coupling minimal.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.core.config import settings
from app.core.rag.provider_types import (
    AssetProviderType,
    EmbeddingProviderType,
    EvidenceBlocksProviderType,
    MetadataProviderType,
    VectorSearchProviderType,
)
from app.core.rag.providers import (
    AssetProvider,
    EmbeddingProvider,
    EvidenceBlocksProvider,
    MetadataProvider,
    VectorSearchProvider,
)


_cache_registry: list[Any] = []


def reset_provider_cache() -> None:
    """Clear all provider caches.

    This is primarily useful for testing to ensure fresh providers
    between test cases.
    """
    for func in _cache_registry:
        cache_clear = getattr(func, "cache_clear", None)
        if callable(cache_clear):
            cache_clear()


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    provider_str = settings.rag_embedding_provider or "httpx"
    provider = EmbeddingProviderType.from_string(provider_str)

    if provider == EmbeddingProviderType.HTTPX:
        from app.core.rag.providers_layra_stack import HttpxEmbeddingProvider

        return HttpxEmbeddingProvider()

    raise ValueError(
        f"Unknown rag_embedding_provider={settings.rag_embedding_provider!r}"
    )


_cache_registry.append(get_embedding_provider)


@lru_cache(maxsize=1)
def get_vector_search_provider() -> VectorSearchProvider:
    provider_str = settings.rag_vector_search_provider or "milvus"
    provider = VectorSearchProviderType.from_string(provider_str)

    if provider == VectorSearchProviderType.MILVUS:
        from app.core.rag.providers_layra_stack import MilvusVectorSearchProvider

        return MilvusVectorSearchProvider()

    if provider == VectorSearchProviderType.MILVUS_COLPALI_PATCH_MAXSIM:
        from app.core.rag.providers_external_milvus import (
            MilvusColPaliPatchMaxSimVectorSearchProvider,
        )

        return MilvusColPaliPatchMaxSimVectorSearchProvider()

    if provider == VectorSearchProviderType.LOCAL_NPZ:
        from app.core.rag.providers_external_files import LocalNpzVectorSearchProvider

        return LocalNpzVectorSearchProvider(
            manifest_jsonl=settings.external_vectors_manifest_jsonl,
            assets_root=settings.external_assets_root,
        )

    raise ValueError(
        f"Unknown rag_vector_search_provider={settings.rag_vector_search_provider!r}"
    )


_cache_registry.append(get_vector_search_provider)


@lru_cache(maxsize=1)
def get_metadata_provider() -> MetadataProvider:
    provider_str = settings.rag_metadata_provider or "layra_stack"
    provider = MetadataProviderType.from_string(provider_str)

    if provider == MetadataProviderType.LAYRA_STACK:
        from app.core.rag.providers_layra_stack import LayraStackMetadataProvider

        return LayraStackMetadataProvider()

    if provider == MetadataProviderType.LAYFLOW_DATA_DIR:
        from app.core.rag.providers_layflow_data import LayflowDataDirMetadataProvider

        return LayflowDataDirMetadataProvider()

    if provider == MetadataProviderType.MILVUS_PAGES_SPARSE:
        from app.core.rag.providers_external_milvus import (
            MilvusPagesSparseMetadataProvider,
        )

        return MilvusPagesSparseMetadataProvider()

    if provider == MetadataProviderType.JSONL:
        from app.core.rag.providers_external_files import (
            JsonlExtractionMetadataProvider,
        )

        return JsonlExtractionMetadataProvider(
            extractions_jsonl=settings.external_extractions_jsonl,
            assets_root=settings.external_assets_root,
        )

    raise ValueError(
        f"Unknown rag_metadata_provider={settings.rag_metadata_provider!r}"
    )


_cache_registry.append(get_metadata_provider)


@lru_cache(maxsize=1)
def get_asset_provider() -> AssetProvider:
    provider_str = settings.rag_asset_provider or "filesystem"
    provider = AssetProviderType.from_string(provider_str)

    if provider == AssetProviderType.FILESYSTEM:
        from app.core.rag.providers_external_files import FilesystemAssetProvider

        return FilesystemAssetProvider()

    raise ValueError(f"Unknown rag_asset_provider={settings.rag_asset_provider!r}")


_cache_registry.append(get_asset_provider)


@lru_cache(maxsize=1)
def get_evidence_blocks_provider() -> EvidenceBlocksProvider:
    provider_str = (
        getattr(settings, "rag_evidence_blocks_provider", "milvus_embeddinglist") or ""
    )
    provider = EvidenceBlocksProviderType.from_string(provider_str)

    if provider == EvidenceBlocksProviderType.MILVUS_EMBEDDINGLIST:
        from app.core.rag.providers_external_milvus_evidence_blocks import (
            MilvusEvidenceBlocksEmbeddingListProvider,
        )

        return MilvusEvidenceBlocksEmbeddingListProvider()

    raise ValueError(f"Unknown rag_evidence_blocks_provider={provider!r}")


_cache_registry.append(get_evidence_blocks_provider)
