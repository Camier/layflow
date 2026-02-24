# Core Services

Settings, logging, circuit breakers, and the unified ChatService (LLM + RAG).

## STRUCTURE

```
core/
├── config.py              # All settings via pydantic BaseSettings + .env discovery
├── logging.py             # Structured JSON logger
├── circuit_breaker.py     # Embedding / LLM / vector DB circuit breakers
├── embeddings.py          # normalize_multivector, downsample_multivector helpers
│
├── llm/
│   ├── chat_service.py    # Unified RAG + LLM chat service (1488 LOC)
│   └── param_normalizers.py
│
└── rag/                   # All RAG providers and pipeline enhancements
    └── (see rag/AGENTS.md)
```

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Settings + env discovery | `config.py` | `.env` at repo root; `external_data_root` defaults to `backend/data` |
| Startup validation | `../main.py` | Enforces `ALLOWED_ORIGINS` when `debug_mode=False` |
| Unified ChatService | `llm/chat_service.py` | RAG injection via `base_used`; formats Evidence Ledger |
| RAG provider registry | `rag/provider_registry.py` | Only import point for providers |
| RAG pipeline enhancements | `rag/rag_pipeline.py` | Cache + rerank wrappers wired into ChatService |
| ColPali retrieval | `rag/providers_external_milvus.py` | Two-stage ANN + MaxSim |
| Binary quantization | `rag/colpali_quantization.py` | 32× storage reduction |
| Token pooling | `rag/token_pooling.py` | 50–67% vector reduction |
| Semantic query cache | `rag/query_cache.py` | Redis-backed, cosine similarity |
| Contextual retrieval | `rag/contextual_retrieval.py` | LLM context headers for chunks |
| Reranking pipeline | `rag/reranking_pipeline.py` | Identity / CrossEncoder / Cohere |
| Circuit breakers | `circuit_breaker.py` | Embedding / LLM / vector DB breakers |

## CHAT SERVICE RAG FLOW

```
ChatService._run_rag_mode()
  1. embed_dense_text(query)
  2. maybe_cache_get(query)          ← RAG_CACHE_ENABLED (default: off)
     └── HIT  → skip to step 6
     └── MISS → continue
  3. vector_search() per base_id     ← VectorSearchProvider
  4. _select_retrieval_candidates()  → cut_score
  5. maybe_rerank(cut_score)         ← RAG_RERANK_ENABLED (default: off)
     maybe_cache_set(cut_score)      ← RAG_CACHE_ENABLED (default: off)
  6. evidence_blocks retrieval       ← optional second stage
  7. LLM call with Evidence Ledger
```

## KEY CONFIG (ENV VARS)

| Env Var | Default | Purpose |
|---------|---------|---------|
| `ALLOWED_ORIGINS` | — | Required when `DEBUG_MODE=false` |
| `MODEL_SERVER_URL` | — | Embedding server URL |
| `MILVUS_URI` | — | Required for Milvus-backed retrieval |
| `RAG_BASE_ID_MAP_JSON` | `""` | Maps workflow baseIds → Milvus collections |
| `EXTERNAL_DATA_ROOT` | `backend/data` | Filesystem metadata root |
| `RAG_CACHE_ENABLED` | `false` | Enable semantic query cache |
| `RAG_RERANK_ENABLED` | `false` | Enable post-retrieval reranking |
| `RAG_RERANK_TYPE` | `identity` | `identity` / `cross_encoder` / `cohere` |

Full RAG config reference: see `rag/AGENTS.md`.

## ANTI-PATTERNS

- Do not commit keys in `.env` or workflow JSON.
- Do not set `ALLOWED_ORIGINS=*` outside debug mode.
- Do not import providers directly — always use `rag/provider_registry.py`.
