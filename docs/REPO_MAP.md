# REPO_MAP

Last generated: 2026-02-26 (UTC)

## 1) Scope and Method

This map was generated with the `repo-cartographer` workflow from repo root (`/LAB/@thesis/layflow`) and intentionally focused on code and operator surfaces:

- Included: `app/`, `services/`, `tools/`, `tests/`, `data/`, `scripts/`, `workflow_output/`, `docs/`, `model_server/`
- Excluded from deep scan: `datalab_extraction/`, `model_weights/`, most of `artifacts/`
- Discovery mode: read-only scan (no source code modifications)

Evidence logs from mapping passes are treated as transient and not retained.

## 2) Top-level Layout (Operational)

- [`app/`](../app/): main FastAPI app, workflow engine runtime, workflow assets, RAG
- [`services/`](../services/): standalone services (rag_proxy)
- [`tools/`](../tools/): backend Python workflow utilities
- [`tests/`](../tests/): test suite
- [`data/`](../data/): runtime data (corpus, logs, experiments)
- [`scripts/`](../scripts/): operator entrypoints (run/status/smoke/eval)
- [`workflow_output/`](../workflow_output/): generated run artifacts + post-processing utilities
- [`docs/`](../docs/): operational and organization docs
- [`model_server/`](../model_server/): local embedding FastAPI service
- [`datalab_extraction/`](../datalab_extraction/): large extracted corpus assets (data, not code)
- [`dist/layflow-headless/`](../dist/layflow-headless/): generated headless bundle mirror

## 3) Primary Services and Entrypoints

### In-repo runnable services

1. Main API service (FastAPI)
- Entrypoint: [`app/main.py`](../app/main.py)
- Run command: `PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090`
- Router mount: [`app/api/router.py`](../app/api/router.py)

2. RAG proxy service (FastAPI)
- Entrypoint: [`services/rag_proxy/app.py`](../services/rag_proxy/app.py)
- Run command (operator default): `scripts/run_rag_proxy.sh`
- Direct dev command (advanced): `cd services/rag_proxy && PYTHONNOUSERSITE=1 uvicorn app:app --host 127.0.0.1 --port 8088`
- Primary endpoint: `POST /rag`

3. Embedding/model server (FastAPI)
- Entrypoint: [`model_server/app.py`](../model_server/app.py)
- Run command: `scripts/run_model_server.sh` (defaults to `127.0.0.1:8005`)
- Endpoints: `/health`, `/embed_text`, `/embed_sparse`

### External/adjacent service launcher

4. LiteLLM proxy launcher
- Wrapper: [`scripts/run_litellm_proxy.sh`](../scripts/run_litellm_proxy.sh)
- Default bind: `127.0.0.1:4000`
- Exposes OpenAI-compatible endpoint (`/v1`)
- Policy: local launch is disabled by default; requires `ALLOW_LOCAL_LITELLM=1`

## 4) API Surface (Main service)

Base prefix is `settings.api_version_url` (default `/api/v1`) from [`app/core/config.py`](../app/core/config.py).

Routers registered in [`app/api/router.py`](../app/api/router.py):

- `/chat`
- `/base`
- `/sse`
- `/config`
- `/workflow`
- `/chatflow`
- `/health`
- `/kb`
- `/eval`
- `/thesis`

Endpoint modules live in [`app/api/endpoints/`](../app/api/endpoints/).

## 5) Internal Modules and Responsibilities

- [`app/core/`](../app/core/): settings, logging, exceptions, provider wiring
  - `core/llm/`: unified LLM services (ChatService facade + 6 extracted components)
- [`app/db/`](../app/db/): Milvus strategies, Mongo/Redis clients, MinIO integration, repositories
- [`app/retrieval/`](../app/retrieval/): embedding calls, evidence ledger (4 submodules), extraction context
  - `evidence_ledger.py`: facade for evidence types, HTML parsing, caption pairing, formatting
- [`app/engine/`](../app/engine/): DAG workflow runtime, checkpointing, sandboxing, MCP tool integration
  - `components/`: 5 extracted handlers (state, events, condition, loop, node execution)
- [`app/models/`](../app/models/): Pydantic models (including api_responses from schema consolidation)
- [`app/workflow_assets/`](../app/workflow_assets/): workflow template and blueprint assets (SSOT)
- [`tools/`](../tools/): canonical backend Python workflow utilities
- [`tests/`](../tests/): template validation test gate

## 6) Build / Test / Run Automation

### Operator scripts (root-level)

Key scripts in [`scripts/`](../scripts/):

- `project_status.sh`, `docs_status.sh`, `release_smoke.sh`
- `headless.sh`, `workflow_ctl.sh`, `smoke_headless_pause_v5.sh`
- `run_model_server.sh`, `run_rag_proxy.sh`, `run_litellm_proxy.sh`
- `eval_gate.py`, `inspect_milvus_collections.py`, `render_workflow_ascii.py`
- `build_headless_bundle.sh`, `refresh_docs_bundle_hf_mcp.py`

### Test entrypoints

- Default project-level guidance: `pytest`
- Current workflow template gate: [`tests/test_workflow_templates_validate.py`](../tests/test_workflow_templates_validate.py)

### Headless validation

- Canonical validator: [`tools/run_workflow_headless.py`](../tools/run_workflow_headless.py)
- Typical command:
  - `PYTHONNOUSERSITE=1 micromamba run -n layflow-ml python tools/run_workflow_headless.py --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json --validate-only`

## 7) Config, Env, and Infra Definitions

### Config/manifests found

- [`requirements.txt`](../requirements.txt)
- [`requirements.nodocker.txt`](../requirements.nodocker.txt)
- [`services/rag_proxy/requirements.txt`](../services/rag_proxy/requirements.txt)
- [`requirements.headless.txt`](../requirements.headless.txt)
- [`requirements.headless_nodocker.txt`](../requirements.headless_nodocker.txt)
- [`pyrightconfig.json`](../pyrightconfig.json)
- Environment template: [`.env.example`](../.env.example)

### CI / container definitions

- `.github/workflows`: not found in this workspace
- `docker-compose*.yml|yaml`: not found
- `Dockerfile*`: not found

## 8) Data Stores, Integrations, and Ports

### Data stores and persistence layers

- MongoDB (primary app persistence): `MONGODB_URL`, repositories under [`app/db/repositories/`](../app/db/repositories/)
- Redis (queue/checkpoints/cache): `REDIS_DSN`/`redis_url`, stream-based workflow events
- Milvus (vector DB): `MILVUS_URI`, retrieval strategy code in [`app/db/milvus.py`](../app/db/milvus.py) and [`app/db/milvus_strategies.py`](../app/db/milvus_strategies.py)
- MinIO upload + object metadata hooks:
  - [`app/retrieval/convert_file.py`](../app/retrieval/convert_file.py)
  - [`app/db/repositories/file.py`](../app/db/repositories/file.py)

### External integrations

- Model server HTTP client (`MODEL_SERVER_URL`) used by RAG components
- LiteLLM/OpenAI-compatible proxy (`LITELLM_PROXY_URL`)
- Jina embeddings API (`jina_embeddings_v4_url`) in [`app/retrieval/get_embedding.py`](../app/retrieval/get_embedding.py)
- MCP tool servers for workflow nodes (`mcp_server_presets_json`, workflow MCP logic)
- Optional Neo4j URI for external metadata providers (`external_neo4j_uri`)

### Port map (defaults observed)

- `8090`: main FastAPI API
- `8088`: RAG proxy
- `8005`: local model server (ColQwen2.5)
- `4000`: LiteLLM proxy
- `19530`: Milvus (native systemd)
- `6383` (example) / `6379` (default local): Redis
- `27017`: MongoDB
- `7687`: Neo4j (optional external metadata provider)

## 9) Repo Metrics Snapshot

Captured from scan on 2026-02-19:

- Services with in-repo FastAPI app definitions: `3`
- Main Python `__main__` entrypoints (scoped scan): `12`
- Backend package markers (`__init__.py`) under `app`: `18`
- API endpoint modules: `10`
- Operator scripts in `scripts/` (`.sh` + `.py`): `16`
- Runtime-gated canonical templates (`tests/test_workflow_templates_validate.py`): `3`
- CI workflows detected: `0`

## 10) Current Canonical Outline Workflow

Template and runtime lane currently used for academic outline generation:

- Template:
  - `app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`
- Runner entrypoint:
  - `scripts/headless.sh`
- Engine entrypoint:
  - `tools/run_workflow_headless.py`
- Runtime orchestrator:
  - `app/engine/workflow_engine.py`
- Retrieval path in headless runs:
  - Direct engine/chat-service provider path (Milvus-backed), not necessarily via HTTP proxy `:8088`.

Validation hooks for this lane:

- `scripts/headless.sh validate --workflow <template>`
- `tests/test_workflow_templates_validate.py`

## 11) Notes and Drift Risks

- Architecture source of truth is `docs/ssot/stack.md`; treat this file as a generated map snapshot, not policy SSOT.
- `dist/layflow-headless/` mirrors selected runtime assets and is generated by [`scripts/build_headless_bundle.sh`](../scripts/build_headless_bundle.sh); treat it as build output, not SSOT.
- Runtime behavior depends on root `.env` (not committed here); [`.env.example`](../.env.example) documents expected keys.
- This workspace intentionally keeps large corpus assets under `datalab_extraction/`; avoid treating that directory as application source.
