# Workflow Templates Guide

Last updated: 2026-02-28

Purpose:
- Define canonical on-disk workflow JSON templates.

## Runtime-Gated Canonical Templates

- `workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
- `workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`

These are the three templates validated by `tests/test_workflow_templates_validate.py`.

## Maintained Templates (Non-Gated)

- `workflow_THESIS_OUTLINE_ADDICTIONS_v1.json`
- `thesis_outline_generation_v1.json`
- `thesis_outline_generation_v2_enhanced.json`
- `thesis_sceletium_micro_outline.json`
- `thesis_sceletium_topics.json`
- `thesis_sceletium_topics_addictions.json`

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

For maintained non-gated template `workflow_THESIS_OUTLINE_ADDICTIONS_v1.json`,
VLM `modelConfig` is templated.
Use `global_variables` instead of hardcoded values:

- `LLM1` (LiteLLM/OpenAI-compatible endpoint, e.g. `http://127.0.0.1:4000/v1`)
- `LLM1_API_KEY`
- `llm_model_reasoner`
- `llm_model_chat`
- `llm_model_outline_writer`
- `llm_model_rag_operator`

This avoids runtime model mismatch when deployment/model aliases change.

## Perf Profile (`workflow_THESIS_OUTLINE_ADDICTIONS_v1.json`)

`perf_profile` now supports: `FAST`, `BALANCED`, `QUALITY`, `EXHAUSTIVE`.

Default is now:

- `perf_profile="EXHAUSTIVE"`

`EXHAUSTIVE` is designed for maximum RAG coverage/coherence checks:

- `active_rag_max_query_vecs=128`
- `active_rag_default_top_k=100`
- `max_coverage_iter=5`
- `max_sequencing_iter=5`
- `max_subsections_for_rag=0` (no subsection cap)

Use this profile when you want the workflow to inspect as much corpus context as possible before final thesis plan synthesis.

## Sequencing Distribution Gate (`workflow_THESIS_OUTLINE_ADDICTIONS_v1.json`)

The sequencing stage now enforces a dedicated distribution coherence signal:

- `distribution_imbalance` is part of `sequencing_blocking_issue_types`
- Included in profile presets (`FAST`, `BALANCED`, `QUALITY`, `EXHAUSTIVE`)
- Included in score-node defaults (`n28_seq_score`, `n38_seq_score_loop`)

Prompts now explicitly ask reviewers to detect and report:

- chapter/section/subsection density imbalance
- overloaded vs underdeveloped parts
- minimal corrective actions (`move_subsection`, `merge_subsections`) to restore harmony

## Validation

```bash
scripts/headless.sh validate \
  --workflow app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```
