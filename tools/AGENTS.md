# Backend Tools

Canonical Python operational tools used by root-level workflow wrappers.

## Scope

This directory is source-of-truth for:

- `run_workflow_headless.py`
- `inspect_data_sources.py`

## Rules

- Prefer `scripts/headless.sh` for operator usage.
- Keep CLI behavior backward compatible unless there is a clear migration note.
- If arguments/defaults change here, update:
  - `scripts/headless.sh`
  - `scripts/workflow_ctl.sh`
  - related docs under `docs/`

## Validation

```bash
micromamba run -n layflow-ml scripts/headless.sh validate \
  --workflow backend/app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```
