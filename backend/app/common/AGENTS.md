# Backend Utilities

Operational glue: background task queue, metrics, and request error handling.

## WHERE TO LOOK
| Task | File | Notes |
|------|------|-------|
| Task queue manager | `backend/app/utils/task_queue.py` | Redis Streams consumer started in `backend/app/main.py` lifespan.
| Error handlers | `backend/app/utils/error_handlers.py` | Central handler for `AppError`.
| Prometheus middleware | `backend/app/utils/prometheus_metrics.py` | Middleware installed in `backend/app/main.py`.
| Time helpers | `backend/app/utils/timezone.py` | Normalizes timestamps.

## CONVENTIONS
- Background execution happens via Redis Streams (not Celery).
