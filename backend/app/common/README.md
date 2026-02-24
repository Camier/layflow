# Utils Module Guide

Last updated: 2026-02-19

Purpose:
- Index runtime helper modules used across API and workflow execution.

## Key Files

- `backend/app/utils/task_queue.py`
  - Redis Streams queue manager and worker orchestration.
- `backend/app/utils/error_handlers.py`
  - Global error handling helpers used by the API layer.
- `backend/app/utils/prometheus_metrics.py`
  - Metrics middleware and instrumentation helpers.
- `backend/app/utils/validation.py`
  - Shared validation helper functions.
- `backend/app/utils/timezone.py`
  - Timestamp normalization utilities.

## Notes

- Keep queue behavior non-destructive and idempotent where possible.
- Match API/runtime conventions defined in `backend/app/utils/AGENTS.md`.
