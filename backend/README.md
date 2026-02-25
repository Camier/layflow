# Backend Guide

Last updated: 2026-02-25

Purpose:
- Document the canonical backend runtime layout.
- Make service start/validation commands discoverable from this directory.

## Layout

- `backend/app/`
  - Main FastAPI package and workflow engine.
- `backend/rag_proxy/`
  - Companion FastAPI service exposing `/rag`.
- `backend/scripts/`
  - Backend-specific Python entrypoints used by top-level wrappers.
- `backend/tests/`
  - Template validation tests and backend checks.
- `backend/data/`
  - Local corpus and metadata support files.
  - See `backend/data/README.md` for data layout.

## Quick Commands

```bash
# Install backend deps
python3 -m pip install -r backend/requirements.txt

# Validate canonical workflow template (no execution)
scripts/headless.sh validate \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json

# Run API
cd backend
PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

## Related Docs

- `backend/app/README.md`
- `backend/ARCHITECTURE.md`
- `backend/rag_proxy/README.md`
- `backend/scripts/README.md`
- `backend/tests/README.md`
- `backend/data/README.md`
- `backend/AGENTS.md`
