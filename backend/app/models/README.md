# Models Guide

Last updated: 2026-02-19

Purpose:
- Document domain model modules used by API and persistence layers.

## Files

- `backend/app/models/chatflow.py`
- `backend/app/models/conversation.py`
- `backend/app/models/knowledge_base.py`
- `backend/app/models/model_config.py`
- `backend/app/models/shared.py`
- `backend/app/models/workflow.py`

## Notes

- Keep cross-model shared structures in `shared.py`.
- Coordinate schema/contract changes with `backend/app/schemas/`.
