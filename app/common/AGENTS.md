# Backend Common

Operational glue: background task queue, metrics, and request error handling.

## WHERE TO LOOK
| Task | File | Notes |
|------|------|-------|
| Task queue manager | `app/common/task_queue.py` | Redis Streams consumer started in `app/main.py` lifespan.
| Error handlers | `app/common/error_handlers.py` | Central handler for `AppError`.
| Prometheus middleware | `app/common/prometheus_metrics.py` | Middleware installed in `app/main.py`.
| Time helpers | `app/common/timezone.py` | Normalizes timestamps.

## CONVENTIONS
- Background execution happens via Redis Streams (not Celery).
