# Repo Organization Guide (layflow)

Last updated: 2026-02-19

Purpose:
- Clarify where source-of-truth files live.
- Reduce accidental edits in generated/archive directories.

## Top-Level Map

- `backend/`
  - Core FastAPI app, workflow engine, RAG services, and canonical workflow templates.
- `scripts/`
  - Operator entrypoints for status, smoke checks, and service launchers.
- `docs/`
  - Active operational and environment documentation.
- `workflow_output/`
  - Generated workflow outputs plus two maintained formatter utilities.
- `artifacts/`
  - Historical diagnostics, run outputs, and archives (non-canonical).
- `datalab_extraction/`
  - Large extracted corpus data.
- `model_server/`
  - Local embedding/model server application.
- `dist/`
  - Generated/exported bundles for distribution; not canonical source.
  - Rebuild headless bundle with `scripts/build_headless_bundle.sh`.
- `model_weights/`
  - Local model checkpoints and weights.

## Canonical Source-of-Truth Locations

- Workflow templates:
  - `backend/app/engine/templates/` (workflow JSON templates)
- Workflow templates docs:
  - `backend/app/workflows/README.md`
  - `backend/app/workflows/WORKFLOWS_VERSIONS.md`
- Runtime scripts:
  - `scripts/`
- Active operator docs:
  - `docs/`

## Disambiguation: `workflow` vs `workflows` vs `dist`

These similarly named paths are not duplicates in ownership:

- `backend/app/workflow/`
  - Runtime engine code (DAG execution, sandbox, checkpoints, node dispatch).
  - Edit here when changing execution behavior.
- `backend/app/workflows/`
  - Workflow assets SSOT (templates, blueprint assets, workflow authoring helpers).
  - Edit here when changing prompts, template JSON, or blueprint code nodes.
- `dist/layflow-headless/backend/app/workflow/` and `dist/layflow-headless/backend/app/workflows/`
  - Generated mirrors from `scripts/build_headless_bundle.sh`.
  - Do not edit directly; rebuild bundle after canonical changes.

Quick rule:
- If you are changing behavior at runtime, edit `backend/app/workflow/`.
- If you are changing template content/assets, edit `backend/app/workflows/`.
- If you are in `dist/`, stop and switch to canonical paths.

## Non-Canonical / Generated Areas

- `artifacts/`
- `workflow_output/` generated run dumps
- `dist/` generated headless bundle

Treat these as reproducible outputs unless explicitly promoted to a canonical path.

## Consolidation Rules

- Prefer grouping reports by theme in `artifacts/` instead of adding loose top-level files.
- Prefer dated archives (`YYYYMMDD`) plus `*.manifest.txt` when moving legacy/generated files.
- Avoid cross-linking new docs to archived files unless required for forensic context.
