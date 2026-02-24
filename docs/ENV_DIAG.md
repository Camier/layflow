# ENV_DIAG.md

Last updated: 2026-02-15

This repo is intentionally sensitive to Python / ML dependency drift. The practical rule is:

- Always run under the micromamba ML env (`layflow-ml`) and set `PYTHONNOUSERSITE=1`.

## What The Model Server Is

The repo-local model server is **not** vLLM and **not** llama.cpp.

It is a Python `FastAPI` server that loads ColQwen2.5 weights via `colpali_engine` + `torch`:

- Server code: `model_server/app.py`
- Start script: `scripts/run_model_server.sh`
- Health endpoint: `GET /health` (returns `{"status":"ok","loaded":true,"device":"cuda:0","dtype":"float16"}`)
- Embedding endpoints: `POST /embed_text`, `POST /embed_sparse`
- **IMPORTANT**: Requires `layflow-ml` env with `torch<2.9.0` for colpali_engine compatibility

### Quick Start

```bash
cd /LAB/@thesis/layflow
micromamba run -n layflow-ml python -m model_server.app --host 127.0.0.1 --port 8005
```

### Testing

```bash
# Health check
curl http://127.0.0.1:8005/health

# Test embedding
curl -X POST http://127.0.0.1:8005/embed_text \
  -H "Content-Type: application/json" \
  -d '{"queries": ["machine learning"]}'
```

## Milvus (Vector DB)

**Native systemd service** (`milvus.service`) running on `http://127.0.0.1:19530`:

- Managed by: `systemctl status milvus`
- Collections: 9 (see `colpali_kanna_128` with 3.5M vectors)
- Key collection: `colpali_kanna_128` (ColPali visual embeddings, dim=128)

### Query Pipeline

```python
# 1. Get query embedding from model server
POST /embed_text → 12 vectors per query (ColPali multi-vector)

# 2. Average vectors (MaxSim) → single 128-dim vector

# 3. Search Milvus
COLLECTION="colpali_kanna_128" → results with page/file metadata
```

### Testing

```python
from pymilvus import connections, Collection

connections.connect('default', host='127.0.0.1', port='19530')
coll = Collection('colpali_kanna_128')
coll.load()
# ... search
```

## Canonical “Start Here”

Interactive shell inside env:

```bash
cd /LAB/@thesis/layflow
scripts/shell_ml.sh
```

One-off command (preferred for scripts/CI):

```bash
cd /LAB/@thesis/layflow
PYTHONNOUSERSITE=1 micromamba run -n layflow-ml <command...>
```

## Known Env Pitfall (Why `python -m ...` Matters)

If you run `micromamba run -n <env> pytest` in an env that does not have `pytest` installed,
your shell may accidentally pick up `~/.local/bin/pytest` (wrong interpreter).

To avoid that class of failure, prefer:

```bash
PYTHONNOUSERSITE=1 micromamba run -n layflow-ml python -m pytest
```

## Key environment knobs

- `LAYFLOW_MAMBA_ENV`
  - Default is `layflow-ml`; used by wrapper scripts to select the micromamba env.
- `LAYFLOW_USE_MAMBA`
  - Used by `scripts/headless.sh`.
  - `true` (default): require micromamba env.
  - `auto`: use micromamba when available, otherwise fall back to local `.venv`.
  - `false`: force local `.venv` fallback (debug use).
- `PYTHONNOUSERSITE=1`
  - Keep this for manual `python -m ...` calls to avoid `~/.local` package drift.
- `REDIS_DSN`
  - Headless scripts commonly use `redis://127.0.0.1:6379`.
  - Main app `.env` template uses `redis://127.0.0.1:6383/0`.

## Snapshot Practice

Capture environment state on demand instead of storing persistent snapshots:

```bash
cd /LAB/@thesis/layflow
PYTHONNOUSERSITE=1 micromamba run -n layflow-ml python -m pip freeze > /tmp/layflow-pip-freeze.txt
```
