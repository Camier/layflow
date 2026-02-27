# API Endpoints Guide

Last updated: 2026-02-19

Purpose:
- Index endpoint modules under `backend/app/api/endpoints/`.

## Endpoint Modules

- `backend/app/api/endpoints/base.py`
  - Base and utility endpoints.
- `backend/app/api/endpoints/chat.py`
  - Chat API entrypoints.
- `backend/app/api/endpoints/chatflow.py`
  - Chatflow-specific endpoints.
- `backend/app/api/endpoints/config.py`
  - Runtime/model configuration endpoints.
- `backend/app/api/endpoints/eval.py`
  - Evaluation/reporting endpoints.
- `backend/app/api/endpoints/health.py`
  - Health checks.
- `backend/app/api/endpoints/knowledge_base.py`
  - Knowledge base and file lifecycle endpoints.
- `backend/app/api/endpoints/sse.py`
  - Server-sent events streaming.
- `backend/app/api/endpoints/thesis.py`
  - Thesis-domain endpoints.
- `backend/app/api/endpoints/workflow.py`
  - Workflow execute/resume/inspect/cancel endpoints.

## Notes

- Register/compose routers in `backend/app/api/router.py`.
- Keep endpoint behavior aligned with `backend/app/api/AGENTS.md`.
