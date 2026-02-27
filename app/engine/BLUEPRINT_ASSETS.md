# Blueprint Assets Guide

Last updated: 2026-02-25

Purpose:
- Define one shared structure/convention reference for thesis blueprint asset directories.
- Keep per-blueprint READMEs focused on variant-specific details.

## Managed Blueprint Asset Directories

- `backend/app/workflow_assets/thesis_blueprint_minutieux/`
- `backend/app/workflow_assets/thesis_blueprint_v3/`

## Common Structure

- `prompts/`
  - Prompt templates consumed by workflow nodes.
- `code_nodes/`
  - Python snippets used by code-node execution.
- Optional helper scripts (variant-specific), e.g. `deploy_v3.py`.

## Shared Conventions

- Treat these directories as authoring source-of-truth assets, not generated output.
- Keep code-node function contracts aligned with workflow JSON expectations.
- Keep prompts/code nodes version-scoped to their blueprint directory.
- Avoid cross-directory imports between blueprint variants unless explicitly documented.

## Validation

- Validate canonical templates after blueprint asset updates:

```bash
micromamba run -n layflow-ml scripts/headless.sh validate \
  --workflow backend/app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```
