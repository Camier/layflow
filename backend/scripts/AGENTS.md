# Backend Scripts

Small Python entrypoints intended to be called by wrappers in `scripts/`.

## WHERE TO LOOK
| Task | File | Notes |
|------|------|-------|
| Validate-only workflow JSON | `backend/scripts/run_workflow_headless.py` | `--validate-only` uses `WorkflowGraph` (no docker required).
| Inspect env/data wiring | `backend/scripts/inspect_data_sources.py` | Prints discovered roots and key env vars.

## COMMANDS
```bash
python3 backend/scripts/run_workflow_headless.py \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json \
  --validate-only
```
