# Workflow Patch Log

Date: 2026-02-19

Target template:
- `backend/app/workflows/templates/workflow_v5_CONFIGURED_FIXED_REFINED.json`

## Summary

- Added two bounded refinement loops before source-finalization/export:
  - Coverage Loop (RAG++)
  - Sequencing Loop
- Added bridging writing layer and bridge validation gate.
- Added runtime performance profile bootstrap node (`FAST|BALANCED|QUALITY`).
- Added engine-level runtime profile application for model + RAG settings.

## Workflow changes

- New nodes: `n0_perf`, `n19_cov_build`, `n20_cov_score`, `n21_cov_gate`, `n22_cov_expand`, `n23_cov_retrieve`, `n24_cov_propose`, `n25_cov_apply`, `n26_cov_inc`, `n27_seq_analyze`, `n28_seq_score`, `n29_seq_gate`, `n30_seq_propose`, `n31_seq_apply`, `n32_seq_inc`, `n33_bridge`, `n34_bridge_validate`, `n35_bridge_gate`.
- Rewired:
  - `n0 -> n1` replaced by `n0 -> n0_perf -> n1`
  - `n8_loop -> n9` replaced by coverage + sequencing loop chain then `n33_bridge -> n9`
  - `n16_app -> n17_exp` replaced by `n16_app -> n34_bridge_validate -> n35_bridge_gate -> (n17_exp|n15_rev)`

## Engine changes

- File: `backend/app/workflow/workflow_engine.py`
- Added runtime profile application hook before each VLM node execution.
- Added scalar coercion helper for global-variable-driven settings.
- Applies:
  - `modelConfig.max_length`, `modelConfig.top_K`, `modelConfig.score_threshold`
  - RAG/evidence settings on `settings.*` using active profile globals.

## New docs/scripts

- `docs/REFINE_LOOPS.md`
- `scripts/lint_outline.py`
- `reports/refine_log_schema.md`

## Safety/constraints

- Code nodes use Layra global-update marker protocol.
- VLM prompts for structured outputs enforce strict JSON.
- Retrieval prompts explicitly disallow fabricated references and allow `doc_ref='unknown'`.
- Loop bounds default to:
  - `max_coverage_iter=2`
  - `max_sequencing_iter=2`
