"""Configuration module with split settings classes.

This package provides modular configuration for the Layflow backend:

Package Structure:
    config/
    ├── base.py       # BaseAppSettings, env discovery functions
    ├── database.py   # Redis, MongoDB, Milvus connection settings
    ├── rag.py        # RAG pipeline, retrieval, evidence blocks
    ├── workflow.py   # Workflow, sandbox, LLM proxy settings
    ├── main.py       # Composed Settings class + validate_settings()
    └── __init__.py   # Re-exports

Classes:
    Settings: Composed settings class (inherits from all modules)
        - All configuration fields accessible as attributes
        - Loads from .env file at repo root
        - Validated by validate_settings()

    BaseAppSettings: Common application settings
        - api_version_url, max_workers, log_level, debug_mode

    DatabaseSettings: Database connection settings
        - Redis: redis_url, redis_dsn, redis_password
        - MongoDB: mongodb_url, mongodb_db, credentials
        - Milvus: milvus_uri, vector_db, hnsw params

    RAGSettings: RAG pipeline configuration
        - Retrieval modes, evidence blocks, caching
        - Provider settings, external stores

    WorkflowSettings: Workflow infrastructure
        - Sandbox, LLM proxy, server settings

Functions:
    validate_settings(): Validate required settings are configured
    _discover_env_file(): Find .env file at repo root
    _discover_external_data_root(): Find backend/data directory

Usage:
    from app.core.config import settings

    # Access any setting
    print(settings.mongodb_url)
    print(settings.rag_retrieval_mode)

    # Validate on startup
    from app.core.config import validate_settings
    validate_settings()
"""

from .base import (
    BaseAppSettings,
    _discover_env_file,
    _discover_external_data_root,
    _DEFAULT_ENV_FILE,
)
from .database import DatabaseSettings
from .rag import RAGSettings
from .workflow import WorkflowSettings
from .main import Settings, validate_settings, settings

__all__ = [
    # Main exports
    "Settings",
    "settings",
    "validate_settings",
    # Component classes
    "BaseAppSettings",
    "DatabaseSettings",
    "RAGSettings",
    "WorkflowSettings",
    # Utilities
    "_discover_env_file",
    "_discover_external_data_root",
    "_DEFAULT_ENV_FILE",
]
