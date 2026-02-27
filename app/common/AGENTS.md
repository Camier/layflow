# Backend Common

Operational glue: background task queue, metrics, and request error handling.

## WHERE TO LOOK
| Task | File | Notes |
|------|------|-------|
| Task queue manager | `backend/app/common/task_queue.py` | Redis Streams consumer started in `backend/app/main.py` lifespan.
| Error handlers | `backend/app/common/error_handlers.py` | Central handler for `AppError`.
| Prometheus middleware | `backend/app/common/prometheus_metrics.py` | Middleware installed in `backend/app/main.py`.
| Time helpers | `backend/app/common/timezone.py` | Normalizes timestamps.

## CONVENTIONS
- Background execution happens via Redis Streams (not Celery).
