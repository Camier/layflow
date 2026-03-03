# App Package

> **Primary documentation**: See root [AGENTS.md](../AGENTS.md) for full repo structure, module guide, commands, and conventions.

## Package-Level Index

| Module | Purpose | Docs |
|--------|---------|------|
| `api/` | REST endpoints | [AGENTS.md](api/AGENTS.md) |
| `common/` | Task queue, middleware, utilities | [AGENTS.md](common/AGENTS.md) |
| `core/` | Config, logging, ChatService, RAG pipeline | [AGENTS.md](core/AGENTS.md) |
| `core/rag/` | All RAG providers + enhancements | [AGENTS.md](core/rag/AGENTS.md) |
| `db/` | MongoDB, Milvus, Redis, repositories | [AGENTS.md](db/AGENTS.md) |
| `engine/` | Workflow execution, sandbox, MCP | [AGENTS.md](engine/AGENTS.md) |
| `eval/` | RAG evaluation metrics | [AGENTS.md](eval/AGENTS.md) |
| `models/` | Pydantic domain models | [AGENTS.md](models/AGENTS.md) |
| `retrieval/` | Embeddings, file processing | [AGENTS.md](retrieval/AGENTS.md) |
| `schemas/` | API response schemas | [AGENTS.md](schemas/AGENTS.md) |
| `framework/` | FastAPI task-routing wrapper | [AGENTS.md](framework/AGENTS.md) |

## Quick Start

```bash
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

---
*Consolidated from root AGENTS.md - 2026-03-03*
