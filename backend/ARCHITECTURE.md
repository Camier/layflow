# Layflow Backend Architecture

## Overview

Layflow is a Python FastAPI backend with workflow engine, RAG tooling, and knowledge base management for thesis work.

## Directory Structure

```
backend/
├── app/
│   ├── api/                    # API layer
│   │   ├── endpoints/          # Route handlers
│   │   │   ├── chat.py         # Chat & conversation endpoints
│   │   │   ├── workflow.py     # Workflow execution endpoints
│   │   │   ├── knowledge_base.py # Knowledge base CRUD
│   │   │   ├── health.py       # Health checks
│   │   │   └── ...
│   │   └── router.py           # API router configuration
│   │
│   ├── core/                   # Core services
│   │   ├── config/             # Configuration (modular)
│   │   │   ├── base.py         # Base settings + env discovery
│   │   │   ├── database.py     # Redis, MongoDB, Milvus settings
│   │   │   ├── rag.py          # RAG pipeline settings
│   │   │   ├── workflow.py     # Workflow infrastructure settings
│   │   │   └── main.py         # Composed Settings class
│   │   ├── config.py           # Backward-compatible wrapper
│   │   │
│   │   ├── llm/                # LLM services
│   │   │   ├── base/           # Low-level infrastructure
│   │   │   │   └── llm_client.py # AsyncOpenAI wrapper
│   │   │   ├── context/        # Context management
│   │   │   │   ├── chat_context.py # ChatContext dataclass
│   │   │   │   └── history_provider.py # History retrieval
│   │   │   ├── chat_service.py # Unified ChatService facade
│   │   │   └── param_normalizers.py
│   │   │
│   │   ├── rag/                # RAG provider abstractions
│   │   │   ├── interfaces.py   # Protocol definitions
│   │   │   ├── providers*.py   # Provider implementations
│   │   │   └── rag_pipeline.py
│   │   │
│   │   ├── logging.py          # Structured logging
│   │   ├── exceptions.py       # Exception hierarchy
│   │   └── embeddings.py       # Embedding utilities
│   │
│   ├── retrieval/              # Retrieval pipeline
│   │   ├── evidence/           # Evidence package (modular)
│   │   │   ├── models.py       # EvidenceItem, EvidenceLedger
│   │   │   ├── anchor.py       # make_anchor_id, AnchorId
│   │   │   ├── geometry.py     # BBox utilities
│   │   │   └── cache.py        # EvidenceBlockCache
│   │   ├── evidence_ledger.py  # Legacy (1210 lines)
│   │   ├── evidence_assets.py  # Image extraction
│   │   ├── citation_integrity.py
│   │   └── ...
│   │
│   ├── db/                     # Database layer
│   │   ├── mongo.py            # MongoDB client
│   │   ├── redis.py            # Redis client
│   │   ├── milvus.py           # Milvus client
│   │   └── repositories/       # Repository pattern
│   │
│   ├── engine/                 # Workflow engine
│   │   ├── workflow_engine.py  # DAG execution
│   │   ├── sandbox.py          # Docker sandbox
│   │   ├── code_scanner.py     # Security scanner
│   │   └── llm_service.py      # Workflow LLM service
│   │
│   ├── models/                 # Pydantic models
│   ├── schemas/                # Response schemas
│   ├── common/                 # Shared utilities
│   └── framework/              # FastAPI framework setup
│   │
├── tests/                      # Test suite
│   ├── test_chat_service_contract.py
│   ├── test_workflow_engine_contract.py
│   ├── test_colpali_quantization.py
│   └── test_policy_no_test_doubles.py
│
└── scripts/                    # Utility scripts
```

## Key Modules

### Configuration (`app/core/config/`)

Modular configuration split into focused modules:
- **base.py**: Common settings, env discovery
- **database.py**: Redis, MongoDB, Milvus connections
- **rag.py**: RAG pipeline configuration (~50 fields)
- **workflow.py**: Sandbox, LLM proxy settings

All existing imports (`from app.core.config import settings`) continue to work.

### LLM Services (`app/core/llm/`)

Layered architecture for LLM operations:
- **base/**: Low-level AsyncOpenAI wrapper with streaming
- **context/**: ChatContext dataclass + HistoryProvider
- **chat_service.py**: Unified facade for RAG + workflow modes

### RAG Providers (`app/core/rag/`)

Protocol-based abstraction layer:
- **interfaces.py**: 5 provider protocols (Embedding, VectorSearch, Metadata, Asset, EvidenceBlocks)
- **provider_registry.py**: Provider factory
- **rag_pipeline.py**: Pipeline orchestration

### Evidence Package (`app/retrieval/evidence/`)

Citation-grade evidence management with caching:
- **models.py**: EvidenceItem, EvidenceLedger dataclasses
- **cache.py**: LRU cache with TTL for chunks.jsonl files
- **anchor.py**: Stable anchor ID generation

## Import Patterns

```python
# Configuration
from app.core.config import settings

# LLM services
from app.core.llm import ChatService, LLMClient, ChatContext

# RAG providers
from app.core.rag.interfaces import VectorSearchProvider

# Evidence
from app.retrieval.evidence import EvidenceLedger, get_evidence_cache
```

## Design Principles

1. **Single Responsibility**: Each module has one clear purpose
2. **Dependency Injection**: Providers injected via registry
3. **Protocol-based Abstraction**: Interfaces over implementations
4. **Backward Compatibility**: Old imports work via re-exports
5. **No Test Doubles**: Policy enforced by test_policy_no_test_doubles.py

## Recent Refactoring

| Before | After |
|--------|-------|
| config.py (591 lines) | 5 modules in config/ |
| chat_service.py (1514 lines) | base/, context/, services/ |
| evidence_ledger.py (1210 lines) | evidence/ package with caching |
