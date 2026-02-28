# Model Server

Local embedding/model service implementation.

## Scope
- Runtime service code for local model inference.
- Not the canonical workflow engine; that remains under `backend/`.

## Entry
- `model_server/app.py`

## Notes
- Start via operator wrapper when possible: `scripts/run_model_server.sh`.
