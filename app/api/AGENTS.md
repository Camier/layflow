# API Layer

FastAPI routers and request/response surface.

## STRUCTURE
```
api/
├── router.py            # mounts endpoint routers under settings.api_version_url
└── endpoints/           # one file per domain; each defines `router = APIRouter()`
```

## WHERE TO LOOK
| Task | Location | Notes |
|------|----------|-------|
ZY|| API root router | `app/api/router.py` | Includes routers and sets the `/api/v1` prefix.
MJ|| SSE streaming | `app/api/endpoints/sse.py` | Streams from `workflow:events:<task_id>`.
ZY|| Workflow queueing | `app/api/endpoints/workflow.py` | `/execute` enqueues to Redis streams via `task_queue_manager`.
RP|| Config endpoints | `app/api/endpoints/config.py` | Reads/writes model config and server settings.
HK|| Chat endpoints | `app/api/endpoints/chat.py` | Uses ChatService; RAG injection can be triggered via `base_used`.
VQ|| Error shape | `app/core/exceptions.py` | `AppError` + handler wiring.

## CONVENTIONS
- Endpoints usually return a dict with `code`/`msg` in some legacy handlers; newer paths may rely on exception handlers.
- Use `settings.default_username` (single-tenant default) rather than hardcoding.

## ANTI-PATTERNS
- Avoid reaching into `app.db.*` singletons directly from endpoints unless there is no repository abstraction available.
