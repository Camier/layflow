# Tooling Docs Map (layflow)

Last updated: 2026-02-26 (consolidation pass v6)

Purpose:
- Give one navigation entrypoint for services, workflows, and operational scripts.
- Keep links scoped to artifacts that exist in this workspace.

## 1) Start Here

- Env template (copy to `.env`): `.env.example`
- Stack architecture SSOT: `docs/ssot/stack.md`
- Architecture boundary proposals (no-code refactor plan): `docs/ARCHITECTURE_BOUNDARY_PROPOSALS.md`
- Docs index: `docs/README.md`
- Repository organization guide: `docs/REPO_ORGANIZATION.md`
- Consolidation plan and priorities: `docs/REPO_CONSOLIDATION_PLAN.md`
- Repository map (services/entrypoints/configs): `docs/REPO_MAP.md`
- Workflow runtime docs: `docs/WORKFLOWS.md`
- Runtime/env diagnostics: `docs/ENV_DIAG.md`
- Headless bundle usage (no Docker): `docs/HEADLESS_BUNDLE_NODOCKER.md`
- Generated doc snapshots (non-canonical): `docs/generated/README.md`
- Artifacts organization guide: `artifacts/README.md`
- Dist/generated bundle policy: `dist/README.md`
- Script index: `scripts/README.md`
- Quick readiness snapshot (non-destructive): `scripts/project_status.sh`
- Docs drift check (non-destructive): `scripts/docs_status.sh` (use --strict for fail-fast)
- Release preflight gate (non-destructive): `scripts/release_smoke.sh`

## 2) Services (Canonical)

- RAG proxy launcher: `scripts/run_rag_proxy.sh`
- Model server launcher: `scripts/run_model_server.sh`
- LiteLLM launcher: `scripts/run_litellm_proxy.sh` (debug-only local launch; requires `ALLOW_LOCAL_LITELLM=1`)

Canonical endpoints used in this repo:
- Redis (main app env template): `redis://127.0.0.1:6383/0`
- Redis (headless default when no env override): `redis://127.0.0.1:6379`
- **Milvus: `http://127.0.0.1:19530`** (native systemd service)
- **Model server: `http://127.0.0.1:8005`** (ColQwen2.5 via colpali_engine)
- LiteLLM (optional): `http://127.0.0.1:4000/v1`

Note:
- `.env` at repo root is the runtime source of truth.
- For local runs, copy `.env.example` to `.env` and keep endpoint values aligned with the canonical set above.
- Headless outline workflows can query Milvus directly through engine/chat-service providers even if the HTTP RAG proxy (`:8088`) is not running.

## 3) Workflow SSOT (Templates, Graphs, Runner)

- Canonical template directory: `app/workflow_assets/templates/`
- Workflow engine runtime README: `app/engine/README.md`
- Workflow assets README (SSOT): `app/workflow_assets/README.md`
- Workflow versions guidance (SSOT): `app/engine/WORKFLOWS_VERSIONS.md`
- Template inventory and governance: `app/workflow_assets/templates/README.md`

Legacy workflow notes and JSON exports are archived under
`artifacts/consolidated_archives/`.
Do not use legacy artifacts as execution/template inputs.

## 4) Execution and Validation Commands

- Headless wrapper (recommended entrypoint; wraps env/redis/runtime setup): `scripts/headless.sh`
- Docs/env drift guard: `scripts/docs_status.sh`
- Release smoke gate: `scripts/release_smoke.sh`
- Headless runner script (canonical Python entrypoint used by wrapper): `tools/run_workflow_headless.py`
- Headless inspect helper (canonical): `tools/inspect_data_sources.py`

## 5) Additional Operator Helpers

For helper-level script inventory and usage notes, use `scripts/README.md`.
Keep this doc focused on navigation, canonical locations, and runtime entrypoints.

## 6) Model Server and Milvus Inspection

- Model server entrypoint: `scripts/run_model_server.sh`
- Model server app module: `model_server/app.py`
- Milvus read-only inspector: `scripts/inspect_milvus_collections.py`

## 7) If Asked "Where Is Truth For X?"

- "What services are in the runtime stack?": `docs/REPO_MAP.md`
- "How do I run service diagnostics?": `docs/ENV_DIAG.md`
- "Which workflow templates are canonical?": `app/workflow_assets/templates/`
- "Are services up right now?": `scripts/project_status.sh`
