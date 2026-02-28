# Workflow Templates Guide

Last updated: 2026-02-28

Purpose:
- Define canonical on-disk workflow JSON templates.

## Canonical Files

- `workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
- `workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`
- `workflow_THESIS_OUTLINE_ADDICTIONS_v1.json`
- `thesis_outline_generation_v1.json`
## Supporting Files

- `test_minimal.json` (validation fixture)
- Domain seed inputs live in `app/workflow_assets/seed_inputs/`

## Archived Legacy Templates (Removed From Runtime Set)

- `workflow_experimental.json` (invalid JSON; legacy experimental duplicate)
- `workflow_v5_CONFIGURED_FIXED_REFINED.json` (invalid JSON duplicate)
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_FAST.json` (archived non-canonical FAST variant)
- Archive record: `artifacts/workflow_template_archives/20260225/README.md`

## Rules

- Keep only runtime/canonical template files in this directory.
- Keep backup snapshots out of this directory (`*.bak*`); archive them under
  `artifacts/workflow_template_archives/`.
- Keep non-workflow JSON out of this directory (seed inputs, data packs, reports).
- Do not commit real secrets (`api_key`, `apiKey`, tokens) in workflow JSON.

## Model Config Variables (No Hardcoded Provider Names)

For `workflow_THESIS_OUTLINE_ADDICTIONS_v1.json`, VLM `modelConfig` is templated.
Use `global_variables` instead of hardcoded values:

- `LLM1` (LiteLLM/OpenAI-compatible endpoint, e.g. `http://127.0.0.1:4000/v1`)
- `LLM1_API_KEY`
- `llm_model_reasoner`
- `llm_model_chat`
- `llm_model_outline_writer`
- `llm_model_rag_operator`

This avoids runtime model mismatch when deployment/model aliases change.

## Validation

```bash
scripts/headless.sh validate \
  --workflow app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```
