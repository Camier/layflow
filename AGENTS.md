# PROJECT KNOWLEDGE BASE

Generated: 2026-02-20
Repo: not a git repository in this workspace (no branch/commit metadata)

## OVERVIEW
Layflow thesis workspace: FastAPI backend + workflow engine + RAG tooling, plus large extracted document corpora and run artifacts.

## QUALITY GATES
- After reading this file, you can: start the API, validate the canonical workflow JSON, and find the SSOT templates directory.
- If you are about to search code: keep scope to `backend/`, `scripts/`, `workflow_output/`, `docs/` unless the task is explicitly about corpus data.

## STRUCTURE
```
./
├── backend/                 # FastAPI app + workflow engine + RAG + workflow templates (core code)
├── scripts/                 # operator scripts (run services, status, utilities)
├── workflow_output/         # run artifacts + formatting utilities (treat most as generated)
├── datalab_extraction/      # large extracted corpora (mostly assets/outputs, not code)
├── docs/                    # small environment/tooling notes
├── model_weights/           # local model weights/checkpoints
└── artifacts/               # misc scratch outputs
```

## WHERE TO LOOK
| Task | Location |
|------|----------|
| Backend details | See `backend/AGENTS.md` |
| Operator scripts | See `scripts/AGENTS.md` |
| Run artifacts | See `workflow_output/AGENTS.md` |
| Corpus data | `datalab_extraction/` (not code) |
| Model weights | `model_weights/` |
| RAG testing | `docs/RAG_TESTING.md` |
| Workflow engine | `docs/WORKFLOWS.md` |

## CONVENTIONS (THIS REPO)
- `.env` SSOT is at repo root (sibling of `backend/`); see `backend/app/core/config.py` for discovery fallbacks.
- FastAPI app is structured as `backend/app/*` with module boundaries (`api`, `common`, `core`, `db`, `engine`, `eval`, `framework`, `models`, `retrieval`, `schemas`).
- Workflow assets (plural) vs engine (singular) are intentionally split:
  - engine: `backend/app/workflow/`
  - assets/SSOT: `backend/app/workflows/`

## ANTI-PATTERNS (THIS PROJECT)
- **Security**: Do not commit real secrets in workflow JSON exports (keys commonly named `api_key` / `apiKey`).
- **Security**: Never set `ALLOWED_ORIGINS=*` outside debug mode; startup will raise.
- **Security**: Never skip `CodeScanner` before sandbox execution.
- **Security**: Never use `eval()` directly — use `safe_eval()` with `__builtins__={}`.
- **Data**: Do not treat `datalab_extraction/` as a code module; keep docs focused on `backend/` and operator scripts.
- **Workflow**: Never modify `experimental/` code nodes directly — they mirror `app/workflows/`.
- **Workflow**: Never assume `TreeNode._instances` is clean — always `clear()` between runs.
- **DB**: Never call `milvus_client` directly — use `VectorDBClientWrapper` or `MilvusManager`.
- **DB**: Never instantiate repositories directly — always go through `RepositoryManager`.
- **Testing**: No test doubles (mocks, fakes, dummies) — enforced by `test_policy_no_test_doubles.py`.

## COMMANDS

### Services
```bash
# Start RAG services
./scripts/run_rag_proxy.sh
./scripts/run_model_server.sh

# Run health checks
curl http://127.0.0.1:8005/health  # Model server
curl http://127.0.0.1:8088/health  # RAG proxy
```

### Testing
```bash
# Run RAG pipeline smoke test
./scripts/test_rag_pipeline.py
./scripts/test_rag_pipeline.py --query "custom query" --top-k 10

# Run pytest tests (all 87 tests passing)
cd backend && PYTHONPATH=. pytest

# Full release smoke
./scripts/release_smoke.sh --with-runtime
```

### Debugging
```bash
# Check Milvus collections
python -c "from pymilvus import connections, utility; connections.connect('default', uri='http://127.0.0.1:19530'); print(utility.list_collections())"

# Inspect model server
curl http://127.0.0.1:8005/
```

## NOTES
- This workspace contains thousands of non-code files (images/PDFs under extraction/output dirs); prefer targeted searches under `backend/` for engineering work.
- Default search scope for code: `backend/`, `scripts/`, `workflow_output/`, `docs/` (avoid `datalab_extraction/` and `artifacts/` unless the task is explicitly about data).
- Root-level `test_*.py` and `debug_*.py` files are ad-hoc exploration scripts, not formal tests.

## COMPLEXITY HOTSPOTS (FILES >500 LINES)
| File | Lines | Purpose |
|------|-------|--------|
| `backend/app/core/llm/chat_service.py` | 1488 | Unified RAG + workflow chat service |
| `backend/app/retrieval/evidence_ledger.py` | 1210 | Citation-grade evidence container |
| `backend/app/db/milvus.py` | 983 | Vector DB manager with 5 retrieval strategies |
| `backend/app/workflow/workflow_engine.py` | 943 | DAG traversal, Docker sandbox, Redis checkpoints |
| `backend/rag_proxy/app.py` | 831 | RAG proxy FastAPI service |

## BUILD/CI PATTERNS

- **No Docker/GitHub Actions**: Shell scripts replace Makefile/docker-compose.
- **Micromamba-centric**: Primary env is `layflow-ml`; scripts enforce mamba env checks.
- **Multi-variant requirements**: `requirements.txt` / `requirements.nodocker.txt` / `requirements.headless*.txt`.
- **Release gate**: `scripts/release_smoke.sh` acts as local CI.

## TESTING

- **RAG Pipeline Smoke Test**: `scripts/test_rag_pipeline.py` - Validates embedding, vector search, evidence blocks, and proxy endpoint
- **Pytest**: 87 tests in `backend/tests/` - CoversColPali, ChatService, workflow engine contracts]
- **Release Gate**: `scripts/release_smoke.sh --with-runtime` - Full pre-release validation including live service probe

Detailed documentation: `docs/RAG_TESTING.md`
