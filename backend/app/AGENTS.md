# Backend App Package

Primary Python package for the thesis backend.

## STRUCTURE

```
app/
├── main.py              # FastAPI entrypoint, CORS, lifespan, startup validation
├── api/                 # REST routers + endpoints
├── common/              # Task queue, middleware, shared utilities
├── core/                # Config, logging, ChatService, RAG pipeline
│   └── rag/             # All RAG providers + enhancements
├── db/                  # MongoDB, Milvus, Redis, MinIO repositories
├── engine/              # Workflow engine (DAG, Docker sandbox, MCP, templates)
├── eval/                # RAG evaluation metrics (MRR, NDCG, P@k, R@k)
├── framework/           # FastAPI task-routing wrapper
├── models/              # Pydantic domain models
├── retrieval/           # Evidence ledger, embeddings, file processing
└── schemas/             # API response schemas
```

## WHERE TO LOOK

| Task | Location | Docs |
|------|----------|------|
| FastAPI bootstrap | `main.py` | — |
| REST endpoints | `api/` | [AGENTS.md](api/AGENTS.md) |
| Task queue, middleware | `common/` | [AGENTS.md](common/AGENTS.md) |
| Config, ChatService, RAG | `core/` | [AGENTS.md](core/AGENTS.md) |
| RAG providers + pipeline | `core/rag/` | [AGENTS.md](core/rag/AGENTS.md) |
| Persistence layer | `db/` | [AGENTS.md](db/AGENTS.md) |
| Workflow engine | `engine/` | [AGENTS.md](engine/AGENTS.md) |
| RAG evaluation | `eval/` | [AGENTS.md](eval/AGENTS.md) |
| Evidence ledger, embeddings | `retrieval/` | [AGENTS.md](retrieval/AGENTS.md) |
| Pydantic models | `models/` | [AGENTS.md](models/AGENTS.md) |
| API response schemas | `schemas/` | [AGENTS.md](schemas/AGENTS.md) |
| FastAPI wrapper | `framework/` | [AGENTS.md](framework/AGENTS.md) |

## CONVENTIONS

- `.env` SSOT is at repo root (sibling of `backend/`).
- In non-debug mode, CORS is locked down and raises at startup if misconfigured.
- RAG providers: always via `core/rag/provider_registry.py`, never direct.
- Repositories: always via `RepositoryManager`, never instantiated directly.

## COMMANDS

```bash
cd backend
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

## ANTI-PATTERNS

- Do not put real API keys into committed configs or workflow JSON exports.
- Do not bypass `RepositoryManager` — follow `db/AGENTS.md` rules.
- Do not modify `engine/thesis_blueprint_v3/` code nodes — they are thesis assets.
- Do not assume `TreeNode._instances` is clean — always `clear()` between workflow runs.
