# Common Module Guide

Last updated: 2026-02-25

Purpose:
- Index runtime helper modules used across API and workflow execution.

## Key Files

- `backend/app/common/task_queue.py`
  - Redis Streams queue manager and worker orchestration.
- `backend/app/common/error_handlers.py`
  - Global error handling helpers used by the API layer.
- `backend/app/common/prometheus_metrics.py`
  - Metrics middleware and instrumentation helpers.
- `backend/app/common/validation.py`
  - Shared validation helper functions.
- `backend/app/common/timezone.py`
  - Timestamp normalization utilities.

## Notes

- Keep queue behavior non-destructive and idempotent where possible.
- Match API/runtime conventions defined in `backend/app/common/AGENTS.md`.
