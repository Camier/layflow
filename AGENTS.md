# Layflow Backend

FastAPI application + workflow engine + RAG pipeline for this thesis workspace.

## STRUCTURE

```
layflow/
├── requirements.txt         # Runtime deps (FastAPI, Motor, Redis, Milvus, Docker, …)
├── pytest.ini               # Test config with coverage reporting (--cov=app)
├── pyrightconfig.json       # LSP / Pyright config
├── app/                     # Main FastAPI application
│   ├── main.py              # FastAPI entrypoint, CORS, startup validation
│   ├── api/                 # REST routers + endpoints
│   ├── common/              # Task queue, middleware, shared utilities
│   ├── core/
│   │   ├── config/          # Settings, environment config
│   │   ├── llm/             # ChatService facade + 6 extracted components
│   │   └── rag/             # RAG providers, pipeline enhancements
│   ├── db/                  # MongoDB, Milvus, Redis, MinIO repositories
│   ├── engine/
│   │   ├── components/      # Extracted handlers (state, events, condition, loop, node)
│   │   └── workflow_engine.py  # Core orchestrator
│   ├── workflow_assets/     # Workflow templates + blueprint authoring assets (SSOT)
│   ├── eval/                # RAG evaluation metrics
│   ├── framework/           # FastAPI task-routing wrapper
│   ├── models/              # Pydantic domain models (includes api_responses)
│   ├── retrieval/           # Evidence ledger (4 submodules), embeddings
│   └── schemas/             # Backward-compat facade → models/
├── services/
│   └── rag_proxy/           # Standalone RAG proxy FastAPI service
├── tools/                   # Backend Python workflow utilities
├── tests/                   # Test suite
├── data/                    # Runtime data (corpus, logs, experiments)
├── scripts/                 # Operator scripts
├── docs/                    # Documentation
└── workflow_output/         # Generated outputs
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
| `services/rag_proxy/` | Standalone RAG proxy service | [AGENTS.md](services/rag_proxy/AGENTS.md) |

> **Note**: `app/AGENTS.md` is now a minimal index. This root AGENTS.md is the comprehensive reference.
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
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090

# Run tests with coverage
pytest

# Type check
pyright

# RAG pipeline smoke test
./scripts/test_rag_pipeline.py
```

## CONVENTIONS

- `.env` SSOT is at repo root.
- `debug_mode=False` → `ALLOWED_ORIGINS` must be set explicitly, no `*`.
- Prefer env-provided credentials; never hardcode secrets.
- **Workflow templates SSOT**: `app/workflow_assets/templates/`.
- **Workflow blueprint assets SSOT**: `app/workflow_assets/thesis_blueprint_*/`.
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

## MODULE REFACTORING (2026-02-26)

Three god classes were split into focused modules:

### ChatService Split (`app/core/llm/`)
Original: 1513 lines → Facade (706 lines) + 6 modules:
- `retrieval_orchestrator.py` - RAG embedding, vector search
- `evidence_assembler.py` - Evidence ledger construction
- `message_builder.py` - Chat history, content assembly
- `llm_client.py` - OpenAI API operations
- `citation_gate.py` - Citation validation (workflow mode)
- `chat_persistence.py` - DB persistence

### EvidenceLedger Split (`app/retrieval/`)
Original: 1212 lines → Facade (156 lines) + 4 modules:
- `evidence_types.py` - Core dataclasses
- `evidence_html.py` - HTML table parsing
- `evidence_caption_pairing.py` - Caption matching
- `evidence_formatting.py` - Output formatting

### WorkflowEngine Components (`app/engine/components/`)
5 new components extracted:
- `workflow_state.py` - Redis state persistence
- `redis_events.py` - Event publishing
- `condition_handler.py` - Safe condition evaluation
- `loop_handler.py` - Loop execution
- `node_executor.py` - Node execution

All backward compatibility maintained via facade re-exports.

| File | Lines | Purpose |
|------|-------|---------|
| `app/db/milvus.py` | ~983 | Vector DB manager, 5 retrieval strategies |
| `rag_proxy/app.py` | ~831 | RAG proxy FastAPI service |
| `app/core/llm/chat_service.py` | ~700 | Unified RAG + LLM chat facade |
| `app/core/llm/retrieval_orchestrator.py` | ~540 | RAG retrieval logic |
| `app/retrieval/evidence_caption_pairing.py` | ~520 | Figure/table caption matching |

> Note: The largest files (chat_service, evidence_ledger, workflow_engine) were refactored on 2026-02-26 into focused modules. See `app/core/llm/AGENTS.md`, `app/retrieval/AGENTS.md`, and `app/engine/AGENTS.md` for details.

## ANTI-PATTERNS

- **Security**: Never commit real secrets in workflow JSON exports (`api_key` / `apiKey`).
- **Security**: Never set `ALLOWED_ORIGINS=*` outside debug mode.
- **Security**: Never skip `CodeScanner` before sandbox execution.
- **Security**: Never use `eval()` directly — use `safe_eval()` with `__builtins__={}`.
- **DB**: Never call `milvus_client` directly — use `VectorDBClientWrapper` or provider abstraction.
- **DB**: Never instantiate repositories directly — always go through `RepositoryManager`.
- **Workflow**: Never modify `app/workflow_assets/thesis_blueprint_v3/` code nodes directly — they are thesis assets.
- **Workflow**: Never assume `TreeNode._instances` is clean — always `clear()` between runs.
- **Testing**: No test doubles (mocks, fakes, dummies) — enforced by `test_policy_no_test_doubles.py`.
