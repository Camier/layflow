# Workflow Output Directory Guide

Last updated: 2026-02-20

Purpose:
- Store generated outputs from headless workflow runs.
- Keep only minimal source-like post-processing utilities in this folder.

Current state:
- The only files under version control here are `format_thesis_output.py` and `apply_fixes.py`; there are no checked-in JSON/JSONL/MD dumps yet.
- Consolidation status: boundary is clean (utilities only, no persisted run dumps).
- When a run produces larger artifacts, keep them transient in this directory and then follow the retention recipe below to move them into `artifacts/consolidated_archives/<YYYYMMDD>/` along with a manifest (see `artifacts/consolidated_archives/README.md` for the archive expectations).

## What Is Maintained Here

- `workflow_output/format_thesis_output.py`
  - Formats or merges workflow JSON outputs into markdown.
- `workflow_output/apply_fixes.py`
  - Applies small structural fix-ups to output payloads.

## What Is Usually Generated

- `*.json`, `*.jsonl`, `*.md` run dumps and debug outputs.
- Temporary files from local formatting and inspection passes.

## Usage Rule

- Do not use files in `workflow_output/` as workflow template inputs.
- Use `backend/app/workflows/templates/` as the only canonical template location.

## Retention Recipe

- Keep only the formatter utilities in this folder long-term.
- For generated run dumps:
  - Stage or review them under `workflow_output/` temporarily.
  - Move/archive validated historical outputs under
    `artifacts/consolidated_archives/<YYYYMMDD>/` with a manifest.
  - Remove stale local dumps from `workflow_output/` after archiving.
