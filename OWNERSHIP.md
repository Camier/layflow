# Workspace Ownership (SSOT)

Last updated: 2026-02-20

Purpose:
- Remove ambiguity between similarly named directories.
- Make edit boundaries explicit (canonical source vs generated mirrors).

## Canonical Edit Targets

- `backend/app/workflow/`
  - Runtime workflow engine (execution, loops, sandbox, checkpoints, node dispatch).
  - Edit here for engine behavior.
- `backend/app/workflows/`
  - Workflow assets SSOT (templates, blueprint assets, workflow authoring materials).
  - Edit here for prompts, template JSON, and blueprint code nodes.
- `backend/`, `scripts/`, `docs/`
  - Canonical application, operator tooling, and documentation.

## Generated / Mirror Paths (Do Not Edit)

- `dist/layflow-headless/`
  - Generated mirror bundle.
  - Rebuild via `scripts/build_headless_bundle.sh` after canonical changes.

## Output / Artifact Policy

- `workflow_output/`
  - Maintained utilities: `format_thesis_output.py`, `apply_fixes.py`, `README.md`, `AGENTS.md`.
  - Treat run dumps as generated artifacts; do not use as source templates.
- `artifacts/`
  - Historical/debug/archive data; non-canonical.

## Quick Rule

- Runtime bug or orchestration change -> `backend/app/workflow/`
- Template/prompt/content change -> `backend/app/workflows/`
- If path starts with `dist/` -> switch to canonical path first.
