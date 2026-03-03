> **Note**: This README is for human developers. For AI agent context, see [AGENTS.md](./AGENTS.md).


# Core Module Guide

Last updated: 2026-02-26

Purpose:
- Centralize references for settings and shared runtime services.

## Key Files

- `app/core/config.py`
  - Environment loading, runtime configuration, and validation rules.
- `app/core/exceptions.py`
  - App-level exception definitions.
- `app/core/circuit_breaker.py`
  - Circuit breaker wrappers for external dependencies.
- `app/core/embeddings.py`
  - Embedding-related helper functions.
- `app/core/logging.py`
  - Logging initialization and formatter setup.
- `app/core/llm/chat_service.py`
  - Unified chat service with optional RAG path.
- `app/core/rag/provider_registry.py`
  - Retrieval provider selection and registration.

## Runtime Notes

- In non-debug mode, `ALLOWED_ORIGINS` must be explicitly configured.
- Keep secrets in `.env` or runtime env vars, never in committed JSON/templates.

## Related

- `app/core/AGENTS.md`
