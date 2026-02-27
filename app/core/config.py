"""Application settings - Backward compatibility wrapper.

This module re-exports from the new modular config package.
All existing imports continue to work unchanged.

New structure:
    app.core.config/
    ├── base.py       - Base settings, discovery functions
    ├── database.py   - Redis, MongoDB, Milvus settings
    ├── rag.py        - RAG pipeline settings
    ├── workflow.py   - Workflow and infrastructure settings
    └── main.py       - Composed Settings class
"""

# Import everything from the new modular package
from app.core.config.main import Settings, settings, validate_settings
from app.core.config.base import (
    BaseAppSettings,
    _discover_env_file,
    _discover_external_data_root,
    _DEFAULT_ENV_FILE,
    Field,
    BaseSettings,
)

# Re-export all for backward compatibility
__all__ = [
    # Main exports
    "Settings",
    "settings",
    "validate_settings",
    # Base utilities
    "BaseAppSettings",
    "_discover_env_file",
    "_discover_external_data_root",
    "_DEFAULT_ENV_FILE",
    "Field",
    "BaseSettings",
]
