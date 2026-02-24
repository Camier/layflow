# Core Module Guide

Last updated: 2026-02-19

Purpose:
- Centralize references for settings and shared runtime services.

## Key Files

- `backend/app/core/config.py`
  - Environment loading, runtime configuration, and validation rules.
- `backend/app/core/exceptions.py`
  - App-level exception definitions.
- `backend/app/core/circuit_breaker.py`
  - Circuit breaker wrappers for external dependencies.
- `backend/app/core/embeddings.py`
  - Embedding-related helper functions.
- `backend/app/core/logging.py`
  - Logging initialization and formatter setup.
- `backend/app/core/llm/chat_service.py`
  - Unified chat service with optional RAG path.
- `backend/app/core/rag/provider_registry.py`
  - Retrieval provider selection and registration.

## Runtime Notes

- In non-debug mode, `ALLOWED_ORIGINS` must be explicitly configured.
- Keep secrets in `.env` or runtime env vars, never in committed JSON/templates.

## Related

- `backend/app/core/AGENTS.md`
