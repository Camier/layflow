"""Type-safe enums for provider selection.

These enums replace string-based provider selection with type-safe alternatives.
They define the canonical values and their accepted aliases for configuration.
"""

from __future__ import annotations

from enum import Enum


class EmbeddingProviderType(str, Enum):
    """Supported embedding provider types."""

    HTTPX = "httpx"

    # Accepted aliases (for backwards compatibility)
    # http, httpx, model_server, model-server -> HTTPX

    @classmethod
    def from_string(cls, value: str) -> "EmbeddingProviderType":
        """Resolve a string to an enum value, supporting legacy aliases."""
        normalized = value.strip().lower()
        if normalized in ("http", "httpx", "model_server", "model-server"):
            return cls.HTTPX
        raise ValueError(f"Unknown embedding provider: {value!r}")


class VectorSearchProviderType(str, Enum):
    """Supported vector search provider types."""

    MILVUS = "milvus"  # Layra stack integration
    MILVUS_COLPALI_PATCH_MAXSIM = (
        "milvus_colpali_patch_maxsim"  # External Milvus with ColPali
    )
    LOCAL_NPZ = "local_npz"  # Local NPZ files

    @classmethod
    def from_string(cls, value: str) -> "VectorSearchProviderType":
        """Resolve a string to an enum value, supporting legacy aliases."""
        normalized = value.strip().lower()
        if normalized in ("milvus", "layra", "layra_stack", "layra-stack"):
            return cls.MILVUS
        if normalized in (
            "milvus_colpali_patch_maxsim",
            "colpali_milvus",
            "colpali-maxsim",
        ):
            return cls.MILVUS_COLPALI_PATCH_MAXSIM
        if normalized in ("local_npz", "npz", "external_npz", "external-local-npz"):
            return cls.LOCAL_NPZ
        raise ValueError(f"Unknown vector search provider: {value!r}")


class MetadataProviderType(str, Enum):
    """Supported metadata provider types."""

    LAYRA_STACK = "layra_stack"  # MongoDB/Motor
    LAYFLOW_DATA_DIR = "layflow_data_dir"  # Filesystem data directory
    MILVUS_PAGES_SPARSE = "milvus_pages_sparse"  # Milvus sparse sidecar
    JSONL = "jsonl"  # JSONL extraction files

    @classmethod
    def from_string(cls, value: str) -> "MetadataProviderType":
        """Resolve a string to an enum value, supporting legacy aliases."""
        normalized = value.strip().lower()
        if normalized in ("layra", "layra_stack", "mongo", "mongodb"):
            return cls.LAYRA_STACK
        if normalized in (
            "layflow_data_dir",
            "layflow-data-dir",
            "data_dir",
            "filesystem_data_dir",
        ):
            return cls.LAYFLOW_DATA_DIR
        if normalized in (
            "milvus_pages_sparse",
            "pages_sparse",
            "external_pages_sparse",
        ):
            return cls.MILVUS_PAGES_SPARSE
        if normalized in ("jsonl", "external_jsonl", "external-extractions-jsonl"):
            return cls.JSONL
        raise ValueError(f"Unknown metadata provider: {value!r}")


class AssetProviderType(str, Enum):
    """Supported asset provider types."""

    FILESYSTEM = "filesystem"  # Local filesystem

    @classmethod
    def from_string(cls, value: str) -> "AssetProviderType":
        """Resolve a string to an enum value, supporting legacy aliases."""
        normalized = value.strip().lower()
        if normalized in ("fs", "filesystem", "local", "disk", "http", "https"):
            return cls.FILESYSTEM
        raise ValueError(f"Unknown asset provider: {value!r}")


class EvidenceBlocksProviderType(str, Enum):
    """Supported evidence blocks provider types."""

    MILVUS_EMBEDDINGLIST = "milvus_embeddinglist"  # Milvus with embedding list

    @classmethod
    def from_string(cls, value: str) -> "EvidenceBlocksProviderType":
        """Resolve a string to an enum value, supporting legacy aliases."""
        normalized = value.strip().lower()
        if normalized in (
            "milvus_embeddinglist",
            "milvus-embeddinglist",
            "milvus",
            "embeddinglist",
        ):
            return cls.MILVUS_EMBEDDINGLIST
        raise ValueError(f"Unknown evidence blocks provider: {value!r}")
