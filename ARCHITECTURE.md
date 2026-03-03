# Backend Architecture Index

> **Redirect**: This doc is deprecated. See [docs/ssot/stack.md](docs/ssot/stack.md) for the canonical architecture SSOT.
>
> Module refactoring notes (ChatService split, EvidenceLedger split, WorkflowEngine components) are now documented in their respective module AGENTS.md files:
> - `app/core/llm/AGENTS.md`
> - `app/retrieval/AGENTS.md`
> - `app/engine/AGENTS.md`

---

**Historical content below (retained for reference):**

Last updated: 2026-02-26
## Scope

The backend is a FastAPI-based runtime with a workflow engine and RAG pipeline.
This file is an index only; detailed ownership and module contracts live in:
- `AGENTS.md`
- `README.md`
- `app/README.md`
- `docs/REPO_MAP.md`

## Runtime Boundaries

- `app/`
  - API, core services, workflow engine, retrieval, data access, schemas/models.
- `services/rag_proxy/`
  - Companion FastAPI RAG endpoint service.
- `tools/`
  - Canonical backend-local Python workflow tools used by top-level shell wrappers.
- `tests/`
  - Backend test suite (including workflow-template validation).
- `data/`
  - Backend-local corpora, metadata, logs, and experiments.

## Dependency Direction (high-level)

- `app/main.py` wires routers and startup services.
- `app/api/` depends on `core/`, `db/`, `engine/`, `models/`.
- `app/engine/` depends on `core/`, `db/`, `retrieval/`.
- `app/retrieval/` depends on `core/`, `db/`.
- `app/db/` exposes storage/repository abstractions used by higher layers.

## Key Module Structure (2026-02-26 Refactor)

### Core LLM Services (`app/core/llm/`)
Split from monolithic `chat_service.py` (1513 lines) into focused modules:
- `chat_service.py` - Unified facade for RAG and workflow LLM calls
- `retrieval_orchestrator.py` - RAG embedding, vector search, candidate selection
- `evidence_assembler.py` - Evidence ledger construction, image attachment
- `message_builder.py` - Chat history loading, content assembly
- `llm_client.py` - OpenAI streaming/non-streaming client operations
- `citation_gate.py` - Citation validation and repair for workflow nodes
- `chat_persistence.py` - DB persistence for chatflow/conversation turns
- `param_normalizers.py` - Parameter validation and normalization

### Evidence Retrieval (`app/retrieval/`)
Split from monolithic `evidence_ledger.py` (1212 lines) into focused modules:
- `evidence_ledger.py` - Facade re-exporting all evidence symbols
- `evidence_types.py` - Core dataclasses (EvidenceItem, EvidenceLedger)
- `evidence_html.py` - HTML table parsing and text conversion
- `evidence_caption_pairing.py` - Figure/table caption matching from DataLab
- `evidence_formatting.py` - Prompt and markdown output formatting

### Workflow Engine Components (`app/engine/components/`)
Extracted from `workflow_engine.py` for better testability:
- `workflow_state.py` - Redis state save/load
- `redis_events.py` - Event publishing for workflow status
- `condition_handler.py` - Safe condition expression evaluation
- `loop_handler.py` - Loop node execution logic
- `node_executor.py` - Individual node execution (code/VLM)
- `checkpoint_manager.py` - Checkpoint-based rollback (pre-existing)
- `llm_client.py` - LLM client wrapper (pre-existing)

### API Response Models (`app/models/`)
Consolidated from `app/schemas/`:
- `api_responses.py` - ConversationCreateResponse, StatusResponse, etc.
- `schemas/` - Backward-compat facade re-exporting from models

## Source-of-Truth Rules

- Canonical workflow templates live in `app/workflow_assets/templates/`.
- Generated outputs are not source-of-truth (`workflow_output/`, `artifacts/`, `dist/`).
- Historical run outputs are preserved by default; do not delete without explicit request.

## Operational Checks

```bash
./scripts/docs_status.sh --strict
./scripts/project_status.sh
micromamba run -n layflow-ml scripts/headless.sh validate \
  --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```
