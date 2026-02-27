# Backend App Package Guide

Last updated: 2026-02-25

Purpose:
- Provide an index for the `backend/app/` package.
- Point contributors to the right module before making changes.

## Package Map

- `backend/app/main.py`
  - FastAPI bootstrap, lifespan startup/shutdown, middleware wiring.
- `backend/app/api/`
  - Request/response routers and endpoint modules.
- `backend/app/core/`
  - Settings, logging, circuit breakers, and shared services.
- `backend/app/db/`
  - Milvus/Mongo/Redis/MinIO integration and repositories.
- `backend/app/models/`
  - Domain model classes used by repositories and APIs.
- `backend/app/schemas/`
  - Request/response schema definitions.
- `backend/app/framework/`
  - Framework bootstrap/wiring helpers.
- `backend/app/eval/`
  - Evaluation dataset, metrics, and gate utilities.
- `backend/app/common/`
  - Task queue, middleware, metrics, validation, and shared runtime helpers.
- `backend/app/retrieval/`
  - Evidence ledger and embedding/file processing helpers.
- `backend/app/engine/`
  - Workflow execution runtime engine (graph traversal, sandboxing, MCP bridge).
- `backend/app/workflow_assets/`
  - Workflow templates and blueprint authoring assets (SSOT).

## Run

```bash
cd backend
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

## Per-Module Guides

- `backend/app/api/README.md`
- `backend/app/api/endpoints/README.md`
- `backend/app/core/README.md`
- `backend/app/db/README.md`
- `backend/app/models/README.md`
- `backend/app/schemas/README.md`
- `backend/app/framework/README.md`
- `backend/app/eval/README.md`
- `backend/app/retrieval/README.md`
- `backend/app/common/README.md`
- `backend/app/engine/README.md`
- `backend/app/engine/components/README.md`
- `backend/app/engine/WORKFLOWS_VERSIONS.md`
- `backend/app/workflow_assets/README.md`
- `backend/app/workflow_assets/templates/README.md`
- `backend/app/workflow_assets/thesis_blueprint_minutieux/README.md`
- `backend/app/workflow_assets/thesis_blueprint_v3/README.md`
- `backend/app/engine/utils/README.md`
