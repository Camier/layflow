# RAG Pipeline Testing

Last updated: 2026-02-25

## Overview

This document describes the RAG (Retrieval-Augmented Generation) pipeline testing infrastructure for the Layflow thesis workspace.

## Quick Start

```bash
# Run all RAG pipeline smoke tests
./scripts/test_rag_pipeline.py

# Custom query
./scripts/test_rag_pipeline.py --query "traditional medicine ethnopharmacology" --top-k 10

# Run existing pytest tests
PYTHONPATH=. pytest
```

## Prerequisites

Before running tests, ensure these services are running:

| Service | Port | Purpose | Start Command |
|---------|------|---------|---------------|
| Model Server | 8005 | Embedding provider | `./scripts/run_model_server.sh` |
| Milvus | 19530 | Vector database | `sudo systemctl start milvus` |
| RAG Proxy (optional) | 8088 | HTTP RAG endpoint | `./scripts/run_rag_proxy.sh` |

### Verify Services

```bash
# Check model server
curl http://127.0.0.1:8005/health

# Check Milvus
python -c "from pymilvus import connections; connections.connect('default', uri='http://127.0.0.1:19530'); print('OK')"

# Check RAG proxy
curl http://127.0.0.1:8088/health
```

Note:
- `scripts/test_rag_pipeline.py` marks the RAG proxy HTTP check as `SKIP` if the proxy is down.
- For full 4/4 signal, start the proxy explicitly before running the smoke test.

## Retrieval Paths

There are two valid retrieval paths in this repo:

1. Direct engine path (used by headless workflow runs):
   - `scripts/headless.sh` -> `tools/run_workflow_headless.py`
   - `app/engine/workflow_engine.py` -> `app/engine/llm_service.py`
   - `app/core/llm/chat_service.py` -> Milvus providers
2. HTTP proxy path (used by explicit proxy tests):
   - `services/rag_proxy/app.py` on `127.0.0.1:8088`

Operational implication:
- A workflow run can still be healthy and query RAG when `:8088` is down, as long as Milvus/model server and provider wiring are healthy.

## Test Script

### Location

```
scripts/test_rag_pipeline.py
```

### What It Tests

The smoke test validates each component of the RAG pipeline:

1. **Embedding Service** - Verifies ColQwen2.5 endpoint returns valid embeddings
2. **Vector Search** - Tests ANN search on ColPali patch vectors in Milvus
3. **Evidence Blocks** - Validates second-stage retrieval for fine-grained evidence
4. **RAG Proxy Endpoint** - End-to-end HTTP test of the `/rag` API

### Usage

```bash
# Basic test with default query
./scripts/test_rag_pipeline.py

# Custom parameters
./scripts/test_rag_pipeline.py \
    --query "ethnopharmacology indigenous knowledge" \
    --top-k 10

# Verbose mode (redirect Python stdlib logs)
./scripts/test_rag_pipeline.py 2>&1 | grep -v "httpx\|app.core.logging"
```

### Output Format

```
============================================================
RAG Pipeline Smoke Test
============================================================
Query: traditional medicine ethnopharmacology plants indigenous knowledge
Top-K: 10

[1/4] Testing embedding service...
  ✅ PASS: Got 19-dim embedding

[2/4] Testing vector search (top_k=10)...
  ✅ PASS: Got 10 results
    [1] file_id=1977 - Capps - Scele... page=5 score=0.9695

[3/4] Testing evidence blocks retrieval...
  ✅ PASS: Got 10 evidence blocks
    First block: type=Text page=3 score=0.9961

[4/4] Testing RAG proxy HTTP endpoint...
  ✅ PASS: Request completed in 1.28s
    Sources: 10, Context length: 9253 chars

Passed: 4/4

RAG pipeline smoke test PASSED
```

## Existing Pytest Tests

### Location

```
tests/
├── test_chat_service_contract.py      # ChatService validation
├── test_query_retrieval_contract.py   # RAG provider contracts
├── test_workflow_engine_contract.py   # Workflow DAG execution
├── test_workflow_templates_validate.py # Template validation
└── test_policy_no_test_doubles.py     # Anti-mocking policy
```

### Run Tests

```bash
PYTHONPATH=. pytest                    # All tests
PYTHONPATH=. pytest -v                 # Verbose
PYTHONPATH=. pytest -k "embedding"     # Filter by keyword
PYTHONPATH=. pytest --cov=app          # With coverage report
```

### Test Coverage

| Test File | Count | Purpose |
|-----------|-------|---------|
| `test_query_retrieval_contract.py` | 59 | Embedding providers, ColPali quantization, token pooling, citation validation |
| `test_chat_service_contract.py` | 8 | ChatService contract validation |
| `test_workflow_engine_contract.py` | 20 | DAG execution, template loading |
| `test_workflow_templates_validate.py` | 2 | Template syntax validation |
| `test_policy_no_test_doubles.py` | 1 | Enforce real services only |

**Total: 87 tests - All passing ✅**

## Release Smoke

The release pipeline includes RAG validation:

```bash
./scripts/release_smoke.sh --with-runtime
```

This runs:
1. Config validation
2. Workflow template validation
3. **pytest gate (`python -m pytest -q`)**
4. Runtime startup probe (requires live services)

## Pipeline Flow

```
User Query
    │
    ▼
[1] EmbeddingProvider.embed_dense_text()
    │  └──> ColQwen2.5 @ http://127.0.0.1:8005/embed_text
    ▼
[2] VectorSearchProvider.search()
    │  ├──> ANN candidate generation (Milvus HNSW)
    │  └──> MaxSim reranking (patch-level)
    ▼
[3] EvidenceBlocksProvider.search()
    │  └──> ColPali evidence block retrieval
    ▼
[4] RAG Proxy /rag endpoint
    ├──> Format kb_context
    ├──> Build evidence ledger
    └──> Return JSON response
```

## Troubleshooting

### "All connection attempts failed"

**Cause:** Model server not running

```bash
./scripts/run_model_server.sh
curl http://127.0.0.1:8005/health
```

### "Milvus not connected"

**Cause:** Milvus service not started

```bash
sudo systemctl start milvus
# Verify
python -c "from pymilvus import connections, utility; connections.connect('default', uri='http://127.0.0.1:19530'); print(utility.list_collections())"
```

### "Empty kb_context"

**Cause:** RAG collection may be empty or query has no matches

```bash
# Check collection exists
python -c "from pymilvus import connections, utility; connections.connect('default', uri='http://127.0.0.1:19530'); print(utility.list_collections())"

# Check sample data
python -c "
from pymilvus import Collection
coll = Collection('colpali_kanna_128')
coll.load()
print(f'Row count: {coll.num_entities}')
samples = coll.query(expr='file_id != \"\"', output_fields=['file_id', 'page_number'], limit=3)
for s in samples:
    print(f'  {s}')
"
```

## Architecture

### Provider Stack

| Layer | Provider | Implementation |
|-------|----------|----------------|
| Embeddings | `HttpxEmbeddingProvider` | HTTP call to model server |
| Vector Search | `MilvusVectorSearchProvider` | Milvus HNSW + MaxSim |
| Metadata | `LayraStackMetadataProvider` | MongoDB/MinIO |
| Evidence Blocks | `MilvusEmbeddingListProvider` | ColPali evidence blocks |

### Configuration

```bash
# .env configuration
MODEL_SERVER_URL=http://127.0.0.1:8005
MILVUS_URI=http://127.0.0.1:19530
RAG_VECTOR_SEARCH_PROVIDER=milvus_colpali_patch_maxsim
EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION=colpali_kanna_128
RAG_EVIDENCE_BLOCKS_COLLECTION=colpali_kanna_128_evidence_blocks_el
```

## Performance Benchmarks

Typical response times on reference hardware:

| Operation | Latency |
|-----------|---------|
| Embedding | ~100ms |
| Vector ANN (top-200) | ~50ms |
| MaxSim rerank (50 pages) | ~150ms |
| Evidence blocks (top-8) | ~100ms |
| **Total RAG pipeline** | **~500ms** |

## Maintenance

### Adding New Tests

1. Create test in `tests/test_*.py`
2. Use pytest conventions (fixtures, async support)
3. Follow `test_policy_no_test_doubles.py` - no mocks!

### Updating Services

```bash
# Model server
./scripts/run_model_server.sh

# RAG proxy
./scripts/run_rag_proxy.sh

# Restart both
./scripts/run_model_server.sh & ./scripts/run_rag_proxy.sh
```

---

**Last updated:** 2026-02-22  
**Test status:** 87/87 passing ✅  
**Smoke test status:** 4/4 passing ✅
