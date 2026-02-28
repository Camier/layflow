# Repo Organization Guide (layflow)

Last updated: 2026-02-26

Purpose:
- Clarify where source-of-truth files live.
- Reduce accidental edits in generated/archive directories.

Canonical architecture contract:
- `docs/ssot/stack.md`

## Top-Level Map

- `app/`
  - Core FastAPI app, workflow runtime engine, RAG services, and workflow assets.
- `services/`
  - Standalone services (rag_proxy).
- `tools/`
  - Backend Python workflow utilities.
- `tests/`
  - Test suite.
- `data/`
  - Runtime data (corpus, logs, experiments).
- `scripts/`
  - Operator entrypoints for status, smoke checks, and service launchers.
- `docs/`
  - Active operational and environment documentation (`docs/*.md`).
  - Generated/snapshot docs live under `docs/generated/` and are non-canonical.
  - Consolidation plan: `docs/REPO_CONSOLIDATION_PLAN.md`.
- `workflow_output/`
  - Generated workflow outputs plus a small tracked reference keep-list.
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
  - `app/workflow_assets/templates/` (workflow JSON templates)
- Workflow templates docs:
  - `app/workflow_assets/README.md`
  - `app/engine/WORKFLOWS_VERSIONS.md`
- Runtime scripts:
  - `scripts/`
- Active operator docs:
  - `docs/`

## Canonical vs Generated (Quick Table)

| Area | Canonical? | Rule |
|------|------------|------|
| `app/` | Yes | Edit runtime/app logic and backend-facing data docs here. |
| `services/` | Yes | Edit standalone service code here. |
| `tools/` | Yes | Edit backend Python workflow utilities here. |
| `tests/` | Yes | Edit test suite here. |
| `data/` | Yes | Runtime data directory (corpus, logs, experiments). |
| `scripts/` | Yes | Edit operator entrypoints and shared shell helpers here. |
| `docs/` | Yes | Keep operational and structural docs here (`docs/*.md`). |
| `docs/generated/` | No | Generated/snapshot docs only; do not treat as runtime or policy SSOT. |
| `workflow_output/` | No (except keep-list) | Treat as generated; only keep tracked reference files listed in `workflow_output/README.md`. |
| `artifacts/` | No | Archive/debug history only; do not treat as runtime source. |
| `dist/` | No | Generated bundle mirror; rebuild from canonical source. |
| `datalab_extraction/` | No (for code edits) | Corpus assets only, not an application module. |

## Disambiguation: `engine` vs `dist`

These similarly named paths are not duplicates in ownership:

- `app/engine/`
  - Runtime engine code (DAG execution, sandbox, checkpoints, node dispatch).
- `app/workflow_assets/`
  - Canonical workflow templates and blueprint authoring assets.
  - Edit here for template/authoring updates.
- `dist/layflow-headless/`
  - Generated mirror from `scripts/build_headless_bundle.sh`.
  - Do not edit directly; rebuild bundle after canonical changes.

Quick rule:
- If you are changing runtime behavior, edit `app/engine/`.
- If you are changing templates/assets, edit `app/workflow_assets/`.
- If you are in `dist/`, stop and switch to canonical paths.

## Non-Canonical / Generated Areas

- `artifacts/`
- `workflow_output/` generated run dumps
- `dist/` generated headless bundle

Treat these as reproducible outputs unless explicitly promoted to a canonical path.

## Output Preservation Rule

- Historical outputs are kept by default.
- Do not delete prior run folders in `workflow_output/` during declutter passes.
- If you need a stable reference set, copy outputs to
  `artifacts/consolidated_archives/<YYYYMMDD>/` and add a manifest.
- Use explicit user approval before any bulk output pruning for disk-space reasons.

## Consolidation Rules

- Prefer grouping reports by theme in `artifacts/` instead of adding loose top-level files.
- Prefer dated archives (`YYYYMMDD`) plus `*.manifest.txt` when moving legacy/generated files.
- Avoid cross-linking new docs to archived files unless required for forensic context.
