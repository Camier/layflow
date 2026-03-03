> **Note**: This README is for human developers. For AI agent context, see [AGENTS.md](./AGENTS.md).


# App Package Guide

Last updated: 2026-02-26

Purpose:
- Provide an index for the `app/` package.
- Point contributors to the right module before making changes.

## Package Map

- `app/main.py`
  - FastAPI bootstrap, lifespan startup/shutdown, middleware wiring.
- `app/api/`
  - Request/response routers and endpoint modules.
- `app/core/`
  - Settings, logging, circuit breakers, and shared services.
- `app/db/`
  - Milvus/Mongo/Redis/MinIO integration and repositories.
- `app/models/`
  - Domain model classes used by repositories and APIs.
- `app/schemas/`
  - Request/response schema definitions.
- `app/framework/`
  - Framework bootstrap/wiring helpers.
- `app/eval/`
  - Evaluation dataset, metrics, and gate utilities.
- `app/common/`
  - Task queue, middleware, metrics, validation, and shared runtime helpers.
- `app/retrieval/`
  - Evidence ledger and embedding/file processing helpers.
- `app/engine/`
  - Workflow execution runtime engine (graph traversal, sandboxing, MCP bridge).
- `app/workflow_assets/`
  - Workflow templates and blueprint authoring assets (SSOT).

## Run

```bash
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

## Per-Module Guides

- `app/api/README.md`
- `app/api/endpoints/README.md`
- `app/core/README.md`
- `app/db/README.md`
- `app/models/README.md`
- `app/schemas/README.md`
- `app/framework/README.md`
- `app/eval/README.md`
- `app/retrieval/README.md`
- `app/common/README.md`
- `app/engine/README.md`
- `app/engine/components/README.md`
- `app/engine/WORKFLOWS_VERSIONS.md`
- `app/workflow_assets/README.md`
- `app/workflow_assets/templates/README.md`
- `app/workflow_assets/thesis_blueprint_minutieux/README.md`
- `app/workflow_assets/thesis_blueprint_v3/README.md`
- `app/engine/utils/README.md`
