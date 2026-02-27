"""Main Settings class composing all configuration modules."""

import logging

from .base import BaseAppSettings
from .database import DatabaseSettings
from .rag import RAGSettings
from .workflow import WorkflowSettings

logger = logging.getLogger(__name__)


class Settings(BaseAppSettings, DatabaseSettings, RAGSettings, WorkflowSettings):
    """Composed settings from all configuration modules.

    This class inherits from:
    - BaseAppSettings: Common app settings (log_level, debug_mode, etc.)
    - DatabaseSettings: Redis, MongoDB, Milvus connections
    - RAGSettings: Retrieval pipeline configuration
    - WorkflowSettings: Workflow engine and infrastructure

    All existing environment variables continue to work.
    """

    pass


def validate_settings() -> None:
    """Validate that required settings are configured.

    Raises:
        ValueError: If critical settings are missing
    """
    global settings

    # Warn if dual-then-rerank mode without base-id map
    if (
        settings.rag_retrieval_mode == "dual_then_rerank"
        and not settings.rag_base_id_map_json.strip()
    ):
        logger.warning(
            "RAG retrieval mode 'dual_then_rerank' selected but 'rag_base_id_map_json' is empty."
        )

    # Validate MongoDB credentials
    critical_settings = {
        "mongodb_root_username": settings.mongodb_root_username,
        "mongodb_root_password": settings.mongodb_root_password,
    }
    missing = [name for name, value in critical_settings.items() if not value]
    if missing:
        raise ValueError(
            f"SECURITY ERROR: Required settings not configured: {', '.join(missing)}. "
            "Please set these via environment variables."
        )

    # Validate hybrid search settings
    if settings.rag_hybrid_enabled:
        if not (0.0 <= settings.rag_hybrid_dense_weight <= 1.0):
            raise ValueError(
                f"rag_hybrid_dense_weight must be between 0.0 and 1.0, got {settings.rag_hybrid_dense_weight}"
            )
        if not (0.0 <= settings.rag_hybrid_sparse_weight <= 1.0):
            raise ValueError(
                f"rag_hybrid_sparse_weight must be between 0.0 and 1.0, got {settings.rag_hybrid_sparse_weight}"
            )
        if settings.rag_hybrid_ranker not in ["rrf", "weighted"]:
            raise ValueError(
                f"rag_hybrid_ranker must be 'rrf' or 'weighted', got {settings.rag_hybrid_ranker}"
            )
        if settings.rag_hybrid_rrf_k <= 0:
            raise ValueError(
                f"rag_hybrid_rrf_k must be a positive integer, got {settings.rag_hybrid_rrf_k}"
            )

    # Validate retrieval mode
    valid_modes = [
        "dense",
        "hybrid",
        "sparse_then_rerank",
        "dual_then_rerank",
        "maxsim_embeddinglist",
    ]
    if settings.rag_retrieval_mode not in valid_modes:
        raise ValueError(
            f"rag_retrieval_mode must be one of: {', '.join(valid_modes)}. "
            f"Got: {settings.rag_retrieval_mode}"
        )


# Create singleton instance
settings = Settings()
