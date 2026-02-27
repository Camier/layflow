"""Core services: configuration, logging, LLM, and RAG providers.

This module provides the foundational services for the Layflow backend:

Package Structure:
    core/
    ├── config.py          # Backward-compatible wrapper → config/
    ├── config/             # NEW: Modular configuration
    │   ├── base.py        # BaseAppSettings, env discovery
    │   ├── database.py    # Redis, MongoDB, Milvus settings
    │   ├── rag.py         # RAG pipeline configuration
    │   ├── workflow.py    # Workflow and infrastructure settings
    │   └── main.py        # Composed Settings class
    ├── llm/               # NEW: LLM services
    │   ├── base/          # LLMClient, streaming infrastructure
    │   ├── context/       # ChatContext, HistoryProvider
    │   ├── chat_service.py # Unified ChatService facade
    │   └── param_normalizers.py
    ├── rag/               # RAG provider abstractions
    │   ├── interfaces.py  # Protocol definitions
    │   ├── providers*.py  # Provider implementations
    │   └── rag_pipeline.py
    ├── logging.py         # Structured logging
    ├── exceptions.py      # Exception hierarchy
    ├── embeddings.py      # Embedding utilities
    └── circuit_breaker.py # Resilience patterns
"""

from app.core.config import settings
from app.core.logging import logger

__all__ = [
    "settings",
    "logger",
]
