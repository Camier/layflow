# Stack SSOT (layflow)

Last updated: 2026-02-26
Status: Canonical

Purpose:
- Define the single source of truth for architecture, service topology, and edit ownership.
- Remove ambiguity between canonical code paths and generated/archive mirrors.

## 1) System Boundaries

Canonical (edit here):
- `app/`
- `services/`
- `tools/`
- `tests/`
- `data/`
- `scripts/`
- `docs/`

Generated or non-canonical (do not use as source code):
- `workflow_output/` (run outputs; keep-list only)
- `artifacts/` (archives and diagnostics)
- `dist/` (generated distribution bundles)
- `datalab_extraction/` (corpus assets)
- `model_weights/` (local checkpoints)
- `reports/`, `workflow_audit/` (historical notes/snapshots)

## 2) Runtime Topology

Primary runtime lane:
1. `scripts/headless.sh`
2. `tools/run_workflow_headless.py`
3. `app/engine/workflow_engine.py`

Core services and endpoints:
- Redis: `redis://127.0.0.1:6383/0` (main app env template)
- Redis (headless fallback): `redis://127.0.0.1:6379`
- Milvus: `http://127.0.0.1:19530`
- Model server: `http://127.0.0.1:8005`
- RAG proxy (optional path): `http://127.0.0.1:8088`
- LiteLLM (optional): `http://127.0.0.1:4000/v1`

Operational note:
- Headless workflows can retrieve via direct engine/provider wiring even if `:8088` is down, as long as Milvus and model server are healthy.

## 3) Workflow Ownership Model

Runtime engine code:
- `app/engine/`

Template and blueprint assets (SSOT):
- `app/workflow_assets/`
- `app/workflow_assets/templates/`

Retrieval and evidence formatting:
- `app/retrieval/`

Rule:
- Never treat `dist/layflow-headless/...` as canonical edit targets.

## 4) Module Architecture (`app`)

- `api/`: HTTP endpoints and routing.
- `common/`: shared middleware, IDs, queue/helpers.
- `core/`: config, LLM integration, RAG provider plumbing.
- `db/`: data access and Milvus integration wrappers.
- `engine/`: workflow graph execution, sandbox, checkpoints.
- `eval/`: evaluation runner/config and score workflows.
- `framework/`: app framework bootstrapping helpers.
- `models/`: typed models for workflow/chat/runtime.
- `retrieval/`: evidence ledger, citation integrity, retrieval transforms.
- `schemas/`: API response/request schema models.
- `workflow_assets/`: canonical templates, prompts, blueprint code nodes.

## 5) Change Routing (What To Edit For X)

- Runtime bug in node execution, loops, pause/resume:
  - `app/engine/`
- Workflow JSON/prompt/blueprint adjustment:
  - `app/workflow_assets/`
- Retrieval quality, citation anchors, evidence formatting:
  - `app/retrieval/` and `app/core/rag/`
- Service startup or operator UX:
  - `scripts/`
- Architecture/runbook policy:
  - `docs/` (this file first)

## 6) Guardrails

- Do not commit secrets in JSON or docs (`api_key`, `apiKey`, bearer tokens).
- Do not set `ALLOWED_ORIGINS=*` outside debug mode.
- Do not bypass code sandbox scanning before execution.
- Do not use `workflow_output/` outputs as template inputs.
- Do not edit generated mirrors under `dist/`.

## 7) Validation Commands

```bash
./scripts/docs_status.sh --strict
scripts/headless.sh validate --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py
```

## 8) Related Canonical Docs

- `README.md`
- `OWNERSHIP.md`
- `docs/TOOLING_DOCS_MAP.md`
- `docs/REPO_ORGANIZATION.md`
- `docs/WORKFLOWS.md`
