# Workflow Output Directory Guide

Last updated: 2026-02-25

Purpose:
- Store transient run outputs from headless workflow executions.
- Keep only small, intentional reference outputs in git.

## Tracked Keep-List (Active Policy)

These files are intentionally versioned for new additions:
- `workflow_output/README.md`
- `workflow_output/WORKFLOWS.md`
- `workflow_output/sceletium_thesis_data.json`
- `workflow_output/sceletium_thesis_full.md`
- `workflow_output/sceletium_thesis_outline.md`

Everything else in this directory should be treated as generated run state.

## Grandfathered Tracked Historical Outputs

This repository currently includes older tracked run artifacts outside the active keep-list
(for example task-id folders and historical `thesis_run_*` outputs). They are preserved for
provenance and should not be deleted implicitly.

Policy for these historical tracked files:
- Keep them as historical records unless an explicit cleanup request is made.
- Do not treat them as canonical templates or source inputs.
- Do not add new tracked run artifacts outside the active keep-list.

## Generated Artifacts

Typical generated files and directories include:
- `<task_id>/global_variables.json`
- `thesis_run_*/`
- `thesis-sceletium-outline-*/`
- ad-hoc debug dumps (`*.json`, `*.jsonl`, `*.md`)

These artifacts are ignored by default and must not be relied on as source inputs.

## Source Of Truth Rule

- Do not use files in `workflow_output/` as workflow template inputs.
- Use `app/workflow_assets/templates/` as the canonical template location.

## Retention Policy

Historical outputs are intentionally preserved.

For outputs worth preserving long-term:
1. Keep the original run directory in `workflow_output/` (do not delete by default).
2. Optionally add an archive copy under `artifacts/consolidated_archives/<YYYYMMDD>/`.
3. Add a short manifest when archiving so provenance stays clear.

Cleanup rule:
- Do not remove historical output folders unless explicitly requested for space management.
