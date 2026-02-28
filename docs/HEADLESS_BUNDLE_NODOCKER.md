# Layflow Headless Bundle (No Kafka, No Docker)

This bundle runs workflows headless by calling `WorkflowEngine` directly (no API enqueue, no Kafka), and executes code nodes with `HostCodeSandbox`.

## Included capabilities

- Parse and validate workflow JSON (`--validate-only`)
- Execute workflow engine nodes: `start`, `loop`, `condition`, `code`, `vlm`
- Publish workflow state/events to Redis (`workflow:{task_id}`, `workflow:events:{task_id}`)
- Resume/cancel/inspect paused runs via Redis operator keys

## Not included

- Kafka producer/consumer pipeline
- Docker sandbox image/runtime
- Frontend/UI services

## Install

From bundle root:

```bash
python3 -m pip install -r requirements.headless_nodocker.txt
```

## Required runtime env

```bash
export PYTHONPATH=.
export LAYRA_CODE_SANDBOX=host
export ALLOW_HOST_SANDBOX=1
export REDIS_DSN=redis://127.0.0.1:6379
export REDIS_TASK_DB=1
```

If Redis is not running and host is localhost, `scripts/headless.sh` auto-starts a local Redis instance.

## Optional runtime knobs

- `LAYFLOW_USE_MAMBA`
  - `true` (default): require micromamba env.
  - `auto`: try micromamba first, then local `.venv` fallback.
  - `false`: force `.venv` fallback.
- `LAYFLOW_MAMBA_ENV`
  - Override default env name (`layflow-ml`) used by wrapper scripts.
- `LAYFLOW_REDIS_DIR`
  - Override local ephemeral Redis work/log directory (`/tmp/layflow-redis-<port>` by default).

## Validate a workflow

```bash
scripts/headless.sh validate \
  --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```

## Run + pause smoke flow

```bash
scripts/smoke_headless_pause_v5.sh
```

The script prints `task_id`, plus resume commands.

## Inspect / resume / cancel

```bash
scripts/workflow_ctl.sh inspect <task_id>
scripts/workflow_ctl.sh resume-debug <task_id> --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
scripts/workflow_ctl.sh resume-input <task_id> --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
scripts/workflow_ctl.sh cancel <task_id>
```

## VLM notes (Option 2)

VLM nodes use `WorkflowLLMService` + `ChatService`. Depending on selected retrieval providers, you may need additional backing services:

- Redis: always required
- Model provider API key / URL for LLM calls
- For default Layra retrieval (`milvus`, `layra_stack`): Milvus and (optionally) Mongo/asset sources
- For external-file/provider mode: set provider env vars in `app/core/config.py` settings contract (e.g. `RAG_VECTOR_SEARCH_PROVIDER`, `RAG_METADATA_PROVIDER`, `EXTERNAL_DATA_ROOT`, `RAG_BASE_ID_MAP_JSON`)
