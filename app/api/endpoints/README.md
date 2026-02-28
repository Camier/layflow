# API Endpoints Guide

Last updated: 2026-02-26

Purpose:
- Index endpoint modules under `app/api/endpoints/`.

## Endpoint Modules

- `app/api/endpoints/base.py`
  - Base and utility endpoints.
- `app/api/endpoints/chat.py`
  - Chat API entrypoints.
- `app/api/endpoints/chatflow.py`
  - Chatflow-specific endpoints.
- `app/api/endpoints/config.py`
  - Runtime/model configuration endpoints.
- `app/api/endpoints/eval.py`
  - Evaluation/reporting endpoints.
- `app/api/endpoints/health.py`
  - Health checks.
- `app/api/endpoints/knowledge_base.py`
  - Knowledge base and file lifecycle endpoints.
- `app/api/endpoints/sse.py`
  - Server-sent events streaming.
- `app/api/endpoints/thesis.py`
  - Thesis-domain endpoints.
- `app/api/endpoints/workflow.py`
  - Workflow execute/resume/inspect/cancel endpoints.

## Notes

- Register/compose routers in `app/api/router.py`.
- Keep endpoint behavior aligned with `app/api/AGENTS.md`.
