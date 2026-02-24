# Scripts Directory Guide

Last updated: 2026-02-19

Purpose:
- Provide stable operator entrypoints for local runtime, diagnostics, and smoke checks.

## Primary Entry Points

- `scripts/project_status.sh`
  - Local readiness snapshot (env + service reachability).
- `scripts/docs_status.sh`
  - Docs/config drift markers scan (`--strict` available).
- `scripts/release_smoke.sh`
  - Non-destructive release preflight checks.
- `scripts/headless.sh`
  - Headless workflow validate/run/resume/inspect wrapper.
- `scripts/workflow_ctl.sh`
  - Inspect/resume/cancel helpers for paused workflow tasks.

## Service Launchers

- `scripts/run_model_server.sh`
- `scripts/run_rag_proxy.sh`
- `scripts/run_litellm_proxy.sh`

## Utilities

- `scripts/inspect_milvus_collections.py`
- `scripts/render_workflow_ascii.py`
  - ASCII map generator for workflow templates; reads canonical `backend/app/engine/templates`.
- `scripts/smoke_headless_pause_v5.sh`
- `scripts/shell_ml.sh`
- `scripts/build_headless_bundle.sh`
  - Rebuilds `dist/layflow-headless/` from canonical source paths and regenerates bundle-level `README.md` + `AGENTS.md`.
  - Bundle output is generated/ephemeral and should not be treated as a second source tree.
- `scripts/eval_gate.py`
  - Retrieval/eval gate checks used for readiness.
- `scripts/download_colqwen2_5.py`
  - Helper to fetch local ColQwen2.5 model assets.
- `scripts/refresh_docs_bundle_hf_mcp.py`
  - Refreshes the auto-generated Hugging Face MCP section in a docs bundle.
  - Default bundle target is `SSOT_DOCS_BUNDLE_HF_MCP_MILVUS.md` (override with `--bundle`).

## Usage Rule

- Prefer these scripts over ad-hoc commands for repeatability.
- Keep scripts non-destructive by default unless explicitly documented otherwise.
