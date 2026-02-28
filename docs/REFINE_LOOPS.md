# Refine Loops Specification (Coverage + Sequencing)

This document specifies refinement extensions originally prototyped in a legacy
`workflow_v5_CONFIGURED_FIXED_REFINED.json` branch. That branch was removed from
the active runtime template set; use canonical templates under
`app/workflow_assets/templates/` for execution.

## Goals

- Increase thematic coverage before source-finalization/export.
- Improve logical sequencing and transitions.
- Enforce bridging layer for chapter-level narrative continuity.
- Keep iterations bounded and operationally safe.

## Placement in Flow

- Coverage Loop and Sequencing Loop are inserted after micro generation (`n8_loop` exit) and before source flattening/retrieval (`n9`/`n10_loop`).
- Bridging validation gate is inserted between `n16_app` and `n17_exp`.

## Added Nodes

### Performance Profile
- `n0_perf` (`code`): sets active runtime profile variables from `perf_profile` (`FAST|BALANCED|QUALITY`).

### Coverage Loop (RAG++)
- `n19_cov_build` (`code`): BuildCoverageTargets
- `n20_cov_score` (`code`): ScoreCoverage -> `coverage_gaps_found`
- `n21_cov_gate` (`condition`):
  - `condition-0`: `coverage_gaps_found == True and coverage_iter < max_coverage_iter`
  - `condition-1`: exit coverage loop
- `n22_cov_expand` (`vlm`): ExpandGapQueries (FR/EN + synonyms + taxonomy variants)
- `n23_cov_retrieve` (`vlm`): RetrieveGapEvidence (JSON strict, no fabricated sources)
- `n24_cov_propose` (`vlm`): ProposeCoveragePatches
- `n25_cov_apply` (`code`): ApplyCoveragePatches
- `n26_cov_inc` (`code`): increment iteration, cycle to `n20_cov_score`

### Sequencing Loop
- `n27_seq_analyze` (`vlm`): AnalyzeSequencing
- `n28_seq_score` (`code`): ScoreSequencing -> `sequencing_gaps_found`
- `n29_seq_gate` (`condition`):
  - `condition-0`: `sequencing_gaps_found == True and sequencing_iter < max_sequencing_iter`
  - `condition-1`: exit sequencing loop
- `n30_seq_propose` (`vlm`): ProposeSequencingPatches
- `n31_seq_apply` (`code`): ApplySequencingPatches
- `n32_seq_inc` (`code`): increment iteration, cycle to `n27_seq_analyze`

### Bridging Layer
- `n33_bridge` (`code`): injects `chapter_opener`, `chapter_closer`, and `micro_outline._bridges[]`
- `n34_bridge_validate` (`code`): validates bridge/openers/closers completeness
- `n35_bridge_gate` (`condition`):
  - `condition-0`: `bridging_ready == True` -> `n17_exp`
  - `condition-1`: `bridging_ready == False` -> `n15_rev`

## Variable Schema (Added)

### Runtime profile controls
- `perf_profile`: `FAST | BALANCED | QUALITY`
- `perf_heavy_nodes`: `[node_id, ...]`
- `active_max_length_heavy`, `active_max_length_default`
- `active_top_k`, `active_score_threshold`
- `active_rag_max_query_vecs`, `active_rag_default_top_k`, `active_rag_default_score_threshold`
- `active_rag_evidence_blocks_top_k`, `active_rag_evidence_blocks_max_file_ids`
- `active_rag_evidence_blocks_prompt_max_items`, `active_rag_evidence_blocks_prompt_max_text_chars`
- `active_rag_evidence_blocks_attach_images`, `active_rag_evidence_blocks_max_images`

### Coverage loop controls/state
- `max_coverage_iter` (default 2)
- `max_gaps_per_iter` (default 6)
- `coverage_iter`
- `coverage_targets`
- `coverage_report`
- `coverage_gaps_found`
- `expanded_gap_queries`
- `gap_evidence`
- `coverage_patch_actions`

### Sequencing loop controls/state
- `max_sequencing_iter` (default 2)
- `sequencing_iter`
- `sequencing_analysis`
- `sequencing_score`
- `sequencing_gaps_found`
- `sequencing_patch_actions`

### Bridging state
- `bridging_validation_errors`
- `bridging_ready`

## Patch Action Contracts

### Coverage patch actions
- `insert_subsection`
- `insert_section`
- `normalize_terms`
- `add_evidence_slots`

### Sequencing patch actions
- `move_subsection`
- `merge_subsections`
- `add_bridge`
- `rename`

## Layra Protocol Compatibility

- Code nodes update globals using:
  - `####Global variable updated####`
  - `var = <json-or-scalar>` lines
- VLM nodes requiring machine output enforce strict JSON prompts.
- Retrieval prompts explicitly forbid fabricated references and allow `doc_ref='unknown'`.

## Performance Profile Application

Runtime profile values are consumed by `WorkflowEngine._apply_runtime_performance_profile(...)` and applied to:
- node-level `modelConfig` (`max_length`, `top_K`, `score_threshold`)
- selected RAG settings (`settings.rag_*` and evidence-block caps)

This keeps tuning profile-driven without changing node logic.
