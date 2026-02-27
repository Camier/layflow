# Schemas

API response schemas for chat and conversation endpoints.

## STRUCTURE
```
schemas/
├── __init__.py
└── chat_responses.py    # Response models for chat operations
```

## WHERE TO LOOK
| Task | File |
|------|------|
| Conversation responses | `chat_responses.py` |

## CONVENTIONS
- Schemas are **response-only** shapes
- Request models live in `models/`
- Use Pydantic `BaseModel`

## NOTES
- Currently minimal - most API responses return raw DB documents
- Consider expanding for typed API responses
