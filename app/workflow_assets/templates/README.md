# Workflow Templates Guide

Last updated: 2026-02-26

Purpose:
- Define canonical on-disk workflow JSON templates.

## Canonical Files

- `workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
- `workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`
- `thesis_outline_generation_v1.json`
## Supporting Files

- `test_minimal.json` (validation fixture)
- `thesis_sceletium_topics.json` and `thesis_sceletium_micro_outline.json` (domain seed inputs)

## Archived Legacy Templates (Removed From Runtime Set)

- `workflow_experimental.json` (invalid JSON; legacy experimental duplicate)
- `workflow_v5_CONFIGURED_FIXED_REFINED.json` (invalid JSON duplicate)
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_FAST.json` (archived non-canonical FAST variant)
- Archive record: `artifacts/workflow_template_archives/20260225/README.md`

## Rules

- Keep only runtime/canonical template files in this directory.
- Keep backup snapshots out of this directory (`*.bak*`); archive them under
  `artifacts/workflow_template_archives/`.
- Do not commit real secrets (`api_key`, `apiKey`, tokens) in workflow JSON.

## Validation

```bash
scripts/headless.sh validate \
  --workflow app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```
