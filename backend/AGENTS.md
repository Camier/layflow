# Backend

FastAPI application + workflow engine + RAG pipeline for this thesis workspace.

## STRUCTURE

```
backend/
├── requirements.txt         # Runtime deps (FastAPI, Motor, Redis, Milvus, Docker, …)
├── pytest.ini               # Test config with coverage reporting (--cov=app)
├── pyrightconfig.json       # LSP / Pyright config (extraPaths: [".."])
└── app/
    ├── main.py              # FastAPI entrypoint, CORS, startup validation
    ├── api/                 # REST routers + endpoints
    ├── common/              # Task queue, middleware, shared utilities
    ├── core/                # Config, logging, ChatService, RAG pipeline
    ├── db/                  # MongoDB, Milvus, Redis, MinIO repositories
    ├── engine/              # Workflow engine (DAG, Docker sandbox, MCP, templates)
    ├── eval/                # RAG evaluation metrics
    ├── framework/           # FastAPI task-routing wrapper
    ├── models/              # Pydantic domain models
    ├── retrieval/           # Embeddings, file processing, evidence ledger
    ├── schemas/             # API response schemas
    └── rag_proxy/           # Standalone RAG proxy FastAPI service
```

## MODULE GUIDE

| Module | Purpose | Docs |
|--------|---------|------|
| `app/api/` | REST endpoints | [AGENTS.md](app/api/AGENTS.md) |
| `app/common/` | Task queue, middleware, utilities | [AGENTS.md](app/common/AGENTS.md) |
| `app/core/` | Config, logging, ChatService, RAG pipeline | [AGENTS.md](app/core/AGENTS.md) |
| `app/core/rag/` | All RAG providers + enhancements | [AGENTS.md](app/core/rag/AGENTS.md) |
| `app/db/` | MongoDB, Milvus, Redis, repositories | [AGENTS.md](app/db/AGENTS.md) |
| `app/engine/` | Workflow execution, sandbox, MCP | [AGENTS.md](app/engine/AGENTS.md) |
| `app/eval/` | RAG evaluation metrics | [AGENTS.md](app/eval/AGENTS.md) |
| `app/models/` | Pydantic domain models | [AGENTS.md](app/models/AGENTS.md) |
| `app/retrieval/` | Embeddings, file processing | [AGENTS.md](app/retrieval/AGENTS.md) |
| `app/schemas/` | API response schemas | [AGENTS.md](app/schemas/AGENTS.md) |
| `app/framework/` | FastAPI task-routing wrapper | [AGENTS.md](app/framework/AGENTS.md) |
| `rag_proxy/` | Standalone RAG proxy service | [AGENTS.md](rag_proxy/AGENTS.md) |

## DEPENDENCY GRAPH

```
main.py
├── api/        → core/, db/, common/, engine/, models/
├── core/       → db/, common/
│   └── rag/    → (self-contained, no upward deps)
├── db/         → core/
├── engine/     → core/, db/, common/, retrieval/
├── eval/       → core/, db/, retrieval/
├── retrieval/  → core/, db/
└── common/     → core/
```

## COMMANDS

```bash
# Start API
cd backend && PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090

# Run tests with coverage
cd backend && PYTHONPATH=. pytest

# Type check
cd backend && pyright

# RAG pipeline smoke test
cd ../ && ./scripts/test_rag_pipeline.py
```

## CONVENTIONS

- `.env` SSOT is at repo root (sibling of `backend/`).
- `debug_mode=False` → `ALLOWED_ORIGINS` must be set explicitly, no `*`.
- Prefer env-provided credentials; never hardcode secrets.
- **Workflow templates SSOT**: `app/engine/templates/` (not `app/workflows/`).
- **RAG providers**: always via `app/core/rag/provider_registry.py`, never direct.

## RAG PIPELINE ENHANCEMENTS (new)

Six new modules under `app/core/rag/` implement ColPali best practices.
All are **opt-in via env vars** — zero behaviour change by default.

| Enhancement | Module | Activation |
|-------------|--------|------------|
| Binary quantization | `colpali_quantization.py` | Use at index time |
| Token pooling | `token_pooling.py` | Use at index time |
| Semantic query cache | `query_cache.py` | `RAG_CACHE_ENABLED=true` |
| Contextual retrieval | `contextual_retrieval.py` | Call during ingestion |
| Reranking pipeline | `reranking_pipeline.py` | `RAG_RERANK_ENABLED=true` |
| Orchestration wrappers | `rag_pipeline.py` | Wired into `chat_service.py` |

See `app/core/rag/AGENTS.md` for full configuration reference.

## COMPLEXITY HOTSPOTS (files > 500 LOC)

| File | Lines | Purpose |
|------|-------|---------|
| `app/core/llm/chat_service.py` | ~1500 | Unified RAG + LLM chat service |
| `app/retrieval/evidence_ledger.py` | ~1210 | Citation-grade evidence container |
| `app/db/milvus.py` | ~983 | Vector DB manager, 5 retrieval strategies |
| `app/engine/workflow_engine.py` | ~943 | DAG traversal, Docker sandbox, Redis checkpoints |
| `rag_proxy/app.py` | ~831 | RAG proxy FastAPI service |

## ANTI-PATTERNS

- **Security**: Never commit real secrets in workflow JSON exports (`api_key` / `apiKey`).
- **Security**: Never set `ALLOWED_ORIGINS=*` outside debug mode.
- **Security**: Never skip `CodeScanner` before sandbox execution.
- **Security**: Never use `eval()` directly — use `safe_eval()` with `__builtins__={}`.
- **DB**: Never call `milvus_client` directly — use `VectorDBClientWrapper` or provider abstraction.
- **DB**: Never instantiate repositories directly — always go through `RepositoryManager`.
- **Workflow**: Never modify `thesis_blueprint_v3/` code nodes — they are thesis assets.
- **Workflow**: Never assume `TreeNode._instances` is clean — always `clear()` between runs.
- **Testing**: No test doubles (mocks, fakes, dummies) — enforced by `test_policy_no_test_doubles.py`.
