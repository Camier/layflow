# Tooling Docs Map (layflow)

Last updated: 2026-03-03 (consolidation pass v7)

Purpose:
- Give one navigation entrypoint for services, workflows, and operational scripts.
- Keep links scoped to artifacts that exist in this workspace.

> **Cross-link**: For architecture SSOT, see `docs/ssot/stack.md`.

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
- Infrastructure setup: `docs/INFRASTRUCTURE.md`
- Generated doc snapshots (non-canonical): `docs/generated/README.md`
- Artifacts organization guide: `artifacts/README.md`
- Dist/generated bundle policy: `dist/README.md`
- Script index: `scripts/README.md`
- Quick readiness snapshot (non-destructive): `scripts/project_status.sh`
- Docs drift check (non-destructive): `scripts/docs_status.sh` (use --strict for fail-fast)
- Release preflight gate (non-destructive): `scripts/release_smoke.sh`

## 2) Services (Canonical)

### Launchers
- RAG proxy launcher: `scripts/run_rag_proxy.sh`
- Model server launcher: `scripts/run_model_server.sh`
- LiteLLM launcher: `scripts/run_litellm_proxy.sh` (debug-only local launch; requires `ALLOW_LOCAL_LITELLM=1`)

### Canonical Endpoints
| Service | Endpoint | Notes |
|---------|----------|-------|
| Redis (main app) | `redis://127.0.0.1:6383/0` | From `.env` template |
| Redis (headless default) | `redis://127.0.0.1:6379` | When no env override |
| Milvus | `http://127.0.0.1:19530` | Native systemd service |
| Model server | `http://127.0.0.1:8005` | ColQwen2.5 via colpali_engine |
| RAG proxy | `http://127.0.0.1:8088` | Optional HTTP path |
| LiteLLM | `http://127.0.0.1:4000/v1` | Optional, OpenAI-compatible |

**Note**:
- `.env` at repo root is the runtime source of truth.
- For local runs, copy `.env.example` to `.env` and keep endpoint values aligned with the canonical set above.
- Headless outline workflows can query Milvus directly through engine/chat-service providers even if the HTTP RAG proxy (`:8088`) is not running.

## 3) Workflow SSOT (Templates, Graphs, Runner)

- Canonical template directory: `app/workflow_assets/templates/`
- Workflow engine runtime README: `app/engine/README.md`
- Workflow assets README (SSOT): `app/workflow_assets/README.md`
- Workflow versions guidance (SSOT): `app/engine/WORKFLOWS_VERSIONS.md`
- Template inventory and governance: `app/workflow_assets/templates/README.md`

Legacy workflow notes and JSON exports are archived under `artifacts/consolidated_archives/`. Do not use legacy artifacts as execution/template inputs.

## 4) Command Index

### Workflow Execution
| Command | Script | Notes |
|---------|--------|-------|
| Headless wrapper | `scripts/headless.sh` | Recommended entrypoint, wraps env/redis/runtime |
| Headless Python | `tools/run_workflow_headless.py` | Canonical Python entrypoint |
| Workflow control | `scripts/workflow_ctl.sh` | Start, pause, resume, status |

### Headless Options
- `scripts/headless.sh validate --workflow <path>` - Validate template
- `scripts/headless.sh run --workflow <path> --set key=value` - Run workflow
- `scripts/headless.sh resume-debug --workflow <path> --task-id <id>` - Resume paused workflow

### Inspection
- `tools/inspect_data_sources.py` - Headless data source inspector
- `scripts/inspect_milvus_collections.py` - Milvus read-only inspector

### Validation
- `scripts/docs_status.sh` - Docs/env drift guard (use --strict for fail-fast)
- `scripts/release_smoke.sh` - Release preflight gate
- `scripts/project_status.sh` - Quick readiness snapshot
- `PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py` - Template validation tests

### Testing
- `scripts/smoke_rag_e2e.sh` - End-to-end RAG smoke test
- `scripts/smoke_headless_pause_v5.sh` - Headless pause/resume test

### Bundling
- `scripts/build_headless_bundle.sh` - Build headless distribution bundle

### Environment
- `scripts/shell_ml.sh` - ML environment shell (micromamba)

## 5) RAG Pipeline

- RAG testing docs: `docs/RAG_TESTING.md`
- RAG proxy app: `services/rag_proxy/app.py`
- RAG e2e smoke: `scripts/smoke_rag_e2e.sh`

RAG retrieval paths:
1. Direct engine path (default for headless) - queries Milvus via provider wiring
2. HTTP proxy path - via RAG proxy on `:8088`

## 6) Model Server and Milvus Inspection

- Model server entrypoint: `scripts/run_model_server.sh`
- Model server app module: `model_server/app.py`
- Milvus read-only inspector: `scripts/inspect_milvus_collections.py`
- Infrastructure docs: `docs/INFRASTRUCTURE.md`

## 7) Additional Operator Helpers

For helper-level script inventory and usage notes, use `scripts/README.md`. Keep this doc focused on navigation, canonical locations, and runtime entrypoints.

## 8) If Asked "Where Is Truth For X?"

| Question | Answer |
|----------|--------|
| What services are in the runtime stack? | `docs/ssot/stack.md` |
| How do I run service diagnostics? | `docs/ENV_DIAG.md` |
| Which workflow templates are canonical? | `app/workflow_assets/templates/` |
| Are services up right now? | `scripts/project_status.sh` |
| What's the RAG pipeline status? | `docs/RAG_TESTING.md` |
| How do I run a workflow? | `docs/WORKFLOWS.md` |
