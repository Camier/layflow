# Backend Scripts Guide

Last updated: 2026-02-19

Purpose:
- Describe backend-local Python entrypoints used by top-level wrappers.

## Scripts

- `backend/scripts/run_workflow_headless.py`
  - Validate or run workflow JSON in headless mode.
- `backend/scripts/inspect_data_sources.py`
  - Print detected data roots/env configuration for troubleshooting.

## Common Usage

```bash
scripts/headless.sh validate \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```

## Related

- `backend/scripts/AGENTS.md`
- `scripts/headless.sh`
