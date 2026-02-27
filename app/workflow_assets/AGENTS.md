# Workflow Assets

Canonical source-of-truth for workflow templates and blueprint authoring assets.

## Scope

- `templates/` (workflow JSON templates)
- `thesis_blueprint_v3/` (prompts/code_nodes/deploy helpers)
- `thesis_blueprint_minutieux/` (prompts/code_nodes)

Runtime engine code is out of scope here and lives in `backend/app/engine/`.

## Rules

- Keep only canonical runtime templates in `templates/`.
- Do not commit non-empty secrets (`api_key`, `apiKey`, bearer tokens) in workflow JSON.
- Archive legacy/invalid variants under `artifacts/workflow_template_archives/`.

## Validation

```bash
cd backend
PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py
cd ..
scripts/headless.sh validate --workflow backend/app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```
