# Backend Architecture Index

Last updated: 2026-02-25

Purpose:
- Keep a concise backend architecture map without duplicating deep module docs.
- Point to canonical sources that are maintained with code changes.

## Scope

The backend is a FastAPI-based runtime with a workflow engine and RAG pipeline.
This file is an index only; detailed ownership and module contracts live in:
- `backend/AGENTS.md`
- `backend/README.md`
- `backend/app/README.md`
- `docs/REPO_MAP.md`

## Runtime Boundaries

- `backend/app/`
  - API, core services, workflow engine, retrieval, data access, schemas/models.
- `backend/rag_proxy/`
  - Companion FastAPI RAG endpoint service.
- `backend/scripts/`
  - Backend-local Python runners used by top-level shell wrappers.
- `backend/tests/`
  - Backend test suite (including workflow-template validation).
- `backend/data/`
  - Backend-local corpora, metadata, logs, and experiments.

## Dependency Direction (high-level)

- `app/main.py` wires routers and startup services.
- `app/api/` depends on `core/`, `db/`, `engine/`, `schemas/`.
- `app/engine/` depends on `core/`, `db/`, `retrieval/`.
- `app/retrieval/` depends on `core/`, `db/`.
- `app/db/` exposes storage/repository abstractions used by higher layers.

## Source-of-Truth Rules

- Canonical workflow templates live in `backend/app/engine/templates/`.
- Generated outputs are not source-of-truth (`workflow_output/`, `artifacts/`, `dist/`).
- Historical run outputs are preserved by default; do not delete without explicit request.

## Operational Checks

```bash
./scripts/docs_status.sh --strict
./scripts/project_status.sh
micromamba run -n layflow-ml scripts/headless.sh validate \
  --workflow backend/app/engine/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```
