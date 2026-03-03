> **Note**: This README is for human developers. For AI agent context, see [AGENTS.md](./AGENTS.md).


# Scripts Directory Guide

Last updated: 2026-02-25

Purpose:
- Provide stable operator entrypoints for local runtime, diagnostics, and smoke checks.

## Primary Entry Points

- `scripts/project_status.sh`
  - Local readiness snapshot (env + service reachability).
- `scripts/docs_status.sh`
  - Docs/config drift markers scan (`--strict` available).
- `scripts/release_smoke.sh`
  - Non-destructive release preflight checks.
- `scripts/smoke_rag_e2e.sh`
  - Starts model + RAG proxy if needed, runs `test_rag_pipeline.py`, then cleans up.
- `scripts/headless.sh`
  - Headless workflow validate/run/resume/inspect wrapper.
- `scripts/workflow_ctl.sh`
  - Inspect/resume/cancel helpers for paused workflow tasks.

## Service Launchers

- `scripts/run_model_server.sh`
- `scripts/run_rag_proxy.sh`
- `scripts/run_litellm_proxy.sh` (disabled by default; requires `ALLOW_LOCAL_LITELLM=1`)

## Utilities

- `scripts/lib/env.sh`
  - Shared shell helpers for canonical micromamba env detection (`layflow-ml` by default).
- `scripts/lib/redis.sh`
  - Shared Redis host/port parsing and health checks used by workflow scripts.
- `scripts/inspect_milvus_collections.py`
- `scripts/render_workflow_ascii.py`
  - ASCII map generator for workflow templates; reads canonical `app/workflow_assets/templates`.
- `scripts/smoke_headless_pause_v5.sh`
- `scripts/shell_ml.sh`
- `scripts/build_headless_bundle.sh`
  - Rebuilds `dist/layflow-headless/` from canonical source paths and regenerates bundle-level `README.md` + `AGENTS.md`.
  - Bundle output is generated/ephemeral and should not be treated as a second source tree.
- `scripts/eval_gate.py`
  - Retrieval/eval gate checks used for readiness.
  - After approved runs, update:
    - `app/eval/RESULTS.md` with baseline row (date, dataset_id, run_id, metrics, gate).
    - `app/eval/experiments.md` with experiment context and decision.
- `scripts/download_colqwen2_5.py`
  - Helper to fetch local ColQwen2.5 model assets.
- `scripts/refresh_docs_bundle_hf_mcp.py`
  - Refreshes the auto-generated Hugging Face MCP section in a docs bundle.
  - Default bundle target is `SSOT_DOCS_BUNDLE_HF_MCP_MILVUS.md` (override with `--bundle`).

## Usage Rule

- Prefer these scripts over ad-hoc commands for repeatability.
- Keep scripts non-destructive by default unless explicitly documented otherwise.
