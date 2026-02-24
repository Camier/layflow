# Framework

Custom FastAPI framework wrapper for task-based routing.

## STRUCTURE
```
framework/
├── __init__.py
└── app_framework.py    # FastAPIFramework class
```

## WHERE TO LOOK
| Task | File |
|------|------|
| Custom FastAPI setup | `app_framework.py` |

## FastAPIFramework

Provides:
- Task-based routing (`register_task`)
- Sync/async wrapper helpers
- Thread pool executor for blocking tasks

## CONVENTIONS
- Used internally for dynamic task registration
- Most endpoints use standard FastAPI `@router` decorators instead
