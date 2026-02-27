# API Module Guide

Last updated: 2026-02-19

Purpose:
- Describe the API surface in `backend/app/api/`.
- Provide a quick map for endpoint ownership.

## Structure

- `backend/app/api/router.py`
  - Root API router mounted by `backend/app/main.py`.
- `backend/app/api/endpoints/base.py`
  - Base/status endpoints.
- `backend/app/api/endpoints/chat.py`
  - Chat and LLM request handling.
- `backend/app/api/endpoints/chatflow.py`
  - Chatflow endpoint set.
- `backend/app/api/endpoints/config.py`
  - Runtime/model config API.
- `backend/app/api/endpoints/eval.py`
  - Evaluation API endpoints.
- `backend/app/api/endpoints/health.py`
  - Liveness/readiness style checks.
- `backend/app/api/endpoints/knowledge_base.py`
  - Knowledge base and file management endpoints.
- `backend/app/api/endpoints/sse.py`
  - Server-sent events stream for workflow progress.
- `backend/app/api/endpoints/thesis.py`
  - Thesis workflow/domain endpoints.
- `backend/app/api/endpoints/workflow.py`
  - Workflow execute/resume/inspect/cancel endpoints.

## Notes

- Keep routers in per-domain files and wire them in `router.py`.
- Follow constraints in `backend/app/api/AGENTS.md` for error shape and conventions.
- See `backend/app/api/endpoints/README.md` for the endpoint-module index.
