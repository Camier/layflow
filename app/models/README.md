# Models Guide

Last updated: 2026-02-26

Purpose:
- Document domain model modules used by API and persistence layers.

## Files

- `app/models/chatflow.py`
- `app/models/conversation.py`
- `app/models/knowledge_base.py`
- `app/models/model_config.py`
- `app/models/shared.py`
- `app/models/workflow.py`

## Notes

- Keep cross-model shared structures in `shared.py`.
- Coordinate schema/contract changes with `app/schemas/`.
