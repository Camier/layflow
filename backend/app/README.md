# Backend App Package Guide

Last updated: 2026-02-19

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
- `backend/app/rag/`
  - Evidence ledger and embedding/file processing helpers.
- `backend/app/utils/`
  - Task queue, metrics, error handlers, and shared runtime helpers.
- `backend/app/workflow/`
  - Workflow execution engine, graph traversal, sandboxing, MCP bridge.
- `backend/app/workflows/`
  - On-disk workflow templates and authoring assets (SSOT).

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
- `backend/app/rag/README.md`
- `backend/app/utils/README.md`
- `backend/app/workflow/README.md`
- `backend/app/workflow/components/README.md`
- `backend/app/workflows/README.md`
- `backend/app/workflows/templates/README.md`
- `backend/app/workflows/thesis_blueprint_minutieux/README.md`
- `backend/app/workflows/thesis_blueprint_v3/README.md`
- `backend/app/workflows/utils/README.md`
