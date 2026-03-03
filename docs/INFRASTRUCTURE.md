# Infrastructure Setup - Layflow

> **Quick start**: For local dev setup only, see [SETUP_LOCAL_SERVICES.md](../SETUP_LOCAL_SERVICES.md). This document is the full operational reference.

Last updated: 2026-02-21

## Verified Working Stack

| Component | Endpoint | Status | Notes |
|-----------|----------|--------|-------|
| **Milvus** | `http://127.0.0.1:19530` | ✅ Running | Native systemd service |
| **Model Server** | `http://127.0.0.1:8005` | ✅ Running | ColQwen2.5 on CUDA |
| **LiteLLM** | `http://127.0.0.1:4000/v1` | ✅ Running | OpenAI-compatible |
| **Redis** | `redis://127.0.0.1:6379` | ✅ Running | Docker (tez-redis) |

## Milvus Collections

```
colpali_kanna_128         # 3.5M vectors, 128-dim (PRIMARY)
colpali_kanna_128_el     # Evidence ledger
colpali_kanna_128_pages_sparse
colpali_kanna_128_evidence_blocks_el
tez_chunks                # 768-dim document chunks
tez_entities             # Extracted entities
tez_images               # Image embeddings
substance_embeddings     # Substance RAG
molecule_embeddings      # Molecule RAG
```

## Query Pipeline

```python
# 1. Embed query via model server
POST /embed_text → 12 vectors (ColPali multi-vector)

# 2. Average vectors (MaxSim) → 128-dim

# 3. Search Milvus collection "colpali_kanna_128"
#    → returns page_number, filename, image_id
```

### Test Query Results

| Query | Top Result | Score |
|-------|------------|-------|
| machine learning | Indigenous World.pdf p.32 | 0.678 |
| biodiversity | Leonti - Future is Written p.13 | 0.678 |
| traditional medicine | South African Herbal Pharma p.37 | 0.678 |
| benefit sharing | Access and Benefit-Sharing p.67 | 0.726 |

## Environment Requirements

### Model Server

```bash
# Start
cd /LAB/@thesis/layflow
micromamba run -n layflow-ml python -m model_server.app --host 127.0.0.1 --port 8005

# Dependencies (critical versions)
# - torch<2.9.0,>=2.2.0  (colpali_engine requirement)
# - colpali-engine>=0.3.7
# - transformers>=4.40
```

### Milvus

```bash
# Check status
systemctl status milvus

# Connect
from pymilvus import connections, Collection
connections.connect('default', host='127.0.0.1', port='19530')
```

## LLM Configuration (LiteLLM)

LiteLLM proxy at `http://127.0.0.1:4000/v1` routes to multiple providers.

### Workflow Model Mapping

| Node | LiteLLM Model | Provider | Notes |
|------|---------------|----------|-------|
| Requirements | `deepseek/deepseek-reasoner` | deepseek.com | Reasoning model |
| Seed Axes | `deepseek/deepseek-reasoner` | deepseek.com | Reasoning model |
| Extract | `zai-glm-5-coding` | z.ai | GLM-5 coding |
| Macro Gen | `minimax-m2.5` | MiniMax | Fast coding |
| Micro Gen | `cliproxy/kimi-cli` | kimi | Kimi CLI |
| Find Sources | `zai-glm-5-coding` | z.ai | GLM-5 coding |
| Coherence | `deepseek/deepseek-reasoner` | deepseek.com | Reasoning model |
| Human Review | `minimax-m2.5` | MiniMax | Fast coding |
| Display | `zai-glm-5-coding` | z.ai | GLM-5 coding |

### Testing LLM Calls

```bash
curl -X POST http://127.0.0.1:4000/v1/chat/completions \
  -H "Authorization: Bearer sk-REDACTED" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek/deepseek-reasoner",
    "messages": [{"role": "user", "content": "Say OK"}],
    "max_tokens": 5
  }'
```

### Available Models

```
deepseek/deepseek-reasoner  # DeepSeek Reasoner (reasoning)
minimax-m2.5               # MiniMax M2.5 (fast coding)
zai-glm-5-coding          # Z.ai GLM-5 (coding)
cliproxy/kimi-cli          # Kimi CLI (kimi)
```

## Key Environment Variables

```bash
MILVUS_URI=http://127.0.0.1:19530
MODEL_SERVER_URL=http://127.0.0.1:8005
LITELLM_PROXY_URL=http://127.0.0.1:4000/v1
REDIS_DSN=redis://127.0.0.1:6379

# RAG config
RAG_VECTOR_SEARCH_PROVIDER=milvus_colpali_patch_maxsim
RAG_BASE_ID_MAP_JSON='{"thesis_corpus": "colpali_kanna_128"}'
```

## Files Updated

- `docs/TOOLING_DOCS_MAP.md` - Service endpoints
- `docs/ENV_DIAG.md` - Model server + Milvus setup
- `docs/REPO_MAP.md` - Port map
- `tests/test_workflow_templates_validate.py` - Fixed path to templates
- `app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json` - Fixed LLM model names
