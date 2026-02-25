# Workflow Output Directory Guide

Last updated: 2026-02-25

Purpose:
- Store transient run outputs from headless workflow executions.
- Keep only small, intentional reference outputs in git.

## Tracked Keep-List

These files are intentionally versioned:
- `workflow_output/README.md`
- `workflow_output/WORKFLOWS.md`
- `workflow_output/sceletium_thesis_data.json`
- `workflow_output/sceletium_thesis_full.md`
- `workflow_output/sceletium_thesis_outline.md`

Everything else in this directory should be treated as generated run state.

## Generated Artifacts

Typical generated files and directories include:
- `<task_id>/global_variables.json`
- `thesis_run_*/`
- `thesis-sceletium-outline-*/`
- ad-hoc debug dumps (`*.json`, `*.jsonl`, `*.md`)

These artifacts are ignored by default and must not be relied on as source inputs.

## Source Of Truth Rule

- Do not use files in `workflow_output/` as workflow template inputs.
- Use `backend/app/engine/templates/` as the only canonical template location.

## Retention Policy

Historical outputs are intentionally preserved.

For outputs worth preserving long-term:
1. Keep the original run directory in `workflow_output/` (do not delete by default).
2. Optionally add an archive copy under `artifacts/consolidated_archives/<YYYYMMDD>/`.
3. Add a short manifest when archiving so provenance stays clear.

Cleanup rule:
- Do not remove historical output folders unless explicitly requested for space management.
