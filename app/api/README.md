# API Module Guide

Last updated: 2026-02-26

Purpose:
- Describe the API surface in `app/api/`.
- Provide a quick map for endpoint ownership.

## Structure

- `app/api/router.py`
  - Root API router mounted by `app/main.py`.
- `app/api/endpoints/base.py`
  - Base/status endpoints.
- `app/api/endpoints/chat.py`
  - Chat and LLM request handling.
- `app/api/endpoints/chatflow.py`
  - Chatflow endpoint set.
- `app/api/endpoints/config.py`
  - Runtime/model config API.
- `app/api/endpoints/eval.py`
  - Evaluation API endpoints.
- `app/api/endpoints/health.py`
  - Liveness/readiness style checks.
- `app/api/endpoints/knowledge_base.py`
  - Knowledge base and file management endpoints.
- `app/api/endpoints/sse.py`
  - Server-sent events stream for workflow progress.
- `app/api/endpoints/thesis.py`
  - Thesis workflow/domain endpoints.
- `app/api/endpoints/workflow.py`
  - Workflow execute/resume/inspect/cancel endpoints.

## Notes

- Keep routers in per-domain files and wire them in `router.py`.
- Follow constraints in `app/api/AGENTS.md` for error shape and conventions.
- See `app/api/endpoints/README.md` for the endpoint-module index.
