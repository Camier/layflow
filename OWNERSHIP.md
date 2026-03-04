# Workspace Ownership (SSOT)

Last updated: 2026-02-26

Purpose:
- Remove ambiguity between similarly named directories.
- Make edit boundaries explicit (canonical source vs generated mirrors).

## Canonical Edit Targets

- `app/engine/`
  - Runtime workflow engine (execution, loops, sandbox, checkpoints, node dispatch).
  - Edit here for engine behavior and execution lifecycle changes.
- `app/workflow_assets/`
  - Workflow assets SSOT (templates, blueprint assets, workflow authoring materials).
  - Edit here for template/prompt/content changes.
- `app/retrieval/`
  - Retrieval and evidence formatting utilities used by workflow and chat paths.
- `app/`, `services/`, `tools/`, `tests/`, `data/`, `scripts/`, `docs/`
  - Canonical application, operator tooling, and documentation.

## Generated / Mirror Paths (Do Not Edit)

- `dist/layflow-headless/`
  - Generated mirror bundle.
  - Rebuild via `scripts/build_headless_bundle.sh` after canonical changes.

## Output / Artifact Policy

- `workflow_output/`
  - Active keep-list for new tracked files:
    - `workflow_output/README.md`
    - `workflow_output/WORKFLOWS.md`
    - `workflow_output/sceletium_thesis_data.json`
    - `workflow_output/sceletium_thesis_full.md`
    - `workflow_output/sceletium_thesis_outline.md`
  - Historical tracked outputs outside this keep-list are grandfathered and retained
    for provenance; do not treat them as canonical source inputs.
  - Treat run dumps as generated artifacts; do not use as source templates.
- `artifacts/`
  - Historical/debug/archive data; non-canonical.

## Quick Rule

- Runtime bug or orchestration change -> `app/engine/`
- Template/prompt/content change -> `app/workflow_assets/`
- Retrieval/evidence formatting change -> `app/retrieval/`
- If path starts with `dist/` -> switch to canonical path first.
