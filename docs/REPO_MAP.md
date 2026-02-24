# REPO_MAP

Last generated: 2026-02-19 (UTC)

## 1) Scope and Method

This map was generated with the `repo-cartographer` workflow from repo root (`/LAB/@thesis/layflow`) and intentionally focused on code and operator surfaces:

- Included: `backend/`, `scripts/`, `workflow_output/`, `docs/`, `model_server/`
- Excluded from deep scan: `datalab_extraction/`, `model_weights/`, most of `artifacts/`
- Discovery mode: read-only scan (no source code modifications)

Evidence logs from mapping passes are treated as transient and not retained.

## 2) Top-level Layout (Operational)

- [`backend/`](../backend/): main FastAPI app, workflow engine, RAG, templates, tests
- [`scripts/`](../scripts/): operator entrypoints (run/status/smoke/eval)
- [`workflow_output/`](../workflow_output/): generated run artifacts + post-processing utilities
- [`docs/`](../docs/): operational and organization docs
- [`model_server/`](../model_server/): local embedding FastAPI service
- [`datalab_extraction/`](../datalab_extraction/): large extracted corpus assets (data, not code)
- [`dist/layflow-headless/`](../dist/layflow-headless/): generated headless bundle mirror

## 3) Primary Services and Entrypoints

### In-repo runnable services

1. Main API service (FastAPI)
- Entrypoint: [`backend/app/main.py`](../backend/app/main.py)
- Run command: `cd backend && PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090`
- Router mount: [`backend/app/api/router.py`](../backend/app/api/router.py)

2. RAG proxy service (FastAPI)
- Entrypoint: [`backend/rag_proxy/app.py`](../backend/rag_proxy/app.py)
- Run command: `cd backend/rag_proxy && PYTHONNOUSERSITE=1 uvicorn app:app --host 127.0.0.1 --port 8088`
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

## 4) API Surface (Main service)

Base prefix is `settings.api_version_url` (default `/api/v1`) from [`backend/app/core/config.py`](../backend/app/core/config.py).

Routers registered in [`backend/app/api/router.py`](../backend/app/api/router.py):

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

Endpoint modules live in [`backend/app/api/endpoints/`](../backend/app/api/endpoints/).

## 5) Internal Modules and Responsibilities

- [`backend/app/core/`](../backend/app/core/): settings, logging, exceptions, provider wiring
- [`backend/app/db/`](../backend/app/db/): Milvus strategies, Mongo/Redis clients, MinIO integration, repositories
- [`backend/app/rag/`](../backend/app/rag/): embedding calls, evidence ledger, extraction context
- [`backend/app/workflow/`](../backend/app/workflow/): DAG workflow engine, checkpointing, sandboxing, MCP tool integration
- [`backend/app/workflows/`](../backend/app/workflows/): workflow template SSOT and blueprint assets
- [`backend/scripts/`](../backend/scripts/): backend-specific entrypoints (e.g., headless validator)
- [`backend/tests/`](../backend/tests/): template validation test gate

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
- Current backend test gate: [`backend/tests/test_workflow_templates_validate.py`](../backend/tests/test_workflow_templates_validate.py)

### Headless validation

- Canonical validator: [`backend/scripts/run_workflow_headless.py`](../backend/scripts/run_workflow_headless.py)
- Typical command:
  - `python3 backend/scripts/run_workflow_headless.py --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json --validate-only`

## 7) Config, Env, and Infra Definitions

### Config/manifests found

- [`backend/requirements.txt`](../backend/requirements.txt)
- [`backend/requirements.nodocker.txt`](../backend/requirements.nodocker.txt)
- [`backend/rag_proxy/requirements.txt`](../backend/rag_proxy/requirements.txt)
- [`requirements.headless.txt`](../requirements.headless.txt)
- [`requirements.headless_nodocker.txt`](../requirements.headless_nodocker.txt)
- [`pyrightconfig.json`](../pyrightconfig.json), [`backend/pyrightconfig.json`](../backend/pyrightconfig.json)
- Environment template: [`.env.example`](../.env.example)

### CI / container definitions

- `.github/workflows`: not found in this workspace
- `docker-compose*.yml|yaml`: not found
- `Dockerfile*`: not found

## 8) Data Stores, Integrations, and Ports

### Data stores and persistence layers

- MongoDB (primary app persistence): `MONGODB_URL`, repositories under [`backend/app/db/repositories/`](../backend/app/db/repositories/)
- Redis (queue/checkpoints/cache): `REDIS_DSN`/`redis_url`, stream-based workflow events
- Milvus (vector DB): `MILVUS_URI`, retrieval strategy code in [`backend/app/db/milvus.py`](../backend/app/db/milvus.py) and [`backend/app/db/milvus_strategies.py`](../backend/app/db/milvus_strategies.py)
- MinIO object metadata hooks: [`backend/app/db/miniodb.py`](../backend/app/db/miniodb.py)

### External integrations

- Model server HTTP client (`MODEL_SERVER_URL`) used by RAG components
- LiteLLM/OpenAI-compatible proxy (`LITELLM_PROXY_URL`)
- Jina embeddings API (`jina_embeddings_v4_url`) in [`backend/app/rag/get_embedding.py`](../backend/app/rag/get_embedding.py)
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
- Backend package markers (`__init__.py`) under `backend/app`: `18`
- API endpoint modules: `10`
- Operator scripts in `scripts/` (`.sh` + `.py`): `16`
- Canonical workflow templates (`backend/app/engine/templates/*.json`): `2`
- CI workflows detected: `0`

## 10) Notes and Drift Risks

- `dist/layflow-headless/` mirrors selected runtime assets and is generated by [`scripts/build_headless_bundle.sh`](../scripts/build_headless_bundle.sh); treat it as build output, not SSOT.
- Runtime behavior depends on root `.env` (not committed here); [`.env.example`](../.env.example) documents expected keys.
- This workspace intentionally keeps large corpus assets under `datalab_extraction/`; avoid treating that directory as application source.
