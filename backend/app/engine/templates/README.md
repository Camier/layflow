# Workflow Templates Guide

Last updated: 2026-02-19

Purpose:
- Define canonical on-disk workflow JSON templates.

## Canonical Files

- `workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`

## Rules

- Keep only runtime/canonical template files in this directory.
- Do not commit real secrets (`api_key`, `apiKey`, tokens) in workflow JSON.
- Archive timestamped backup/broken snapshots under `artifacts/workflow_template_archives/`.

## Validation

```bash
scripts/headless.sh validate \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```
