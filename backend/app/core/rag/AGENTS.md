# RAG Providers

Provider registry, protocol definitions, and all retrieval implementations for the RAG pipeline.

## STRUCTURE

```
core/rag/
├── providers.py                              # Protocol definitions (VectorSearchProvider, EmbeddingProvider, …)
├── provider_types.py                         # Enum types for provider selection
├── provider_registry.py                      # lru_cache factories — only import point for ChatService
├── retrieval_params.py                       # Shared retrieval parameter helpers
│
├── providers_layra_stack.py                  # Layra-stack providers (Milvus, HTTP embedding)
├── providers_layflow_data.py                 # Filesystem metadata provider
├── providers_external_milvus.py              # ColPali patch MaxSim provider (external Milvus)
├── providers_external_milvus_evidence_blocks.py  # Evidence blocks EmbeddingList provider
├── providers_external_files.py               # Local NPZ + JSONL providers
│
├── colpali_quantization.py                   # Binary quantization + Hamming MaxSim
├── token_pooling.py                          # Hierarchical token pooling
├── query_cache.py                            # Semantic Redis query cache
├── contextual_retrieval.py                   # LLM context header generation
├── reranking_pipeline.py                     # Two-stage retrieve-then-rerank
└── rag_pipeline.py                           # Opt-in orchestration wrappers (wired into ChatService)
```

## WHERE TO LOOK

| Task | File | Notes |
|------|------|-------|
| Add a new provider | `providers.py` + `provider_types.py` + `provider_registry.py` | Follow Protocol pattern |
| Change active provider | `.env` / `RAG_VECTOR_SEARCH_PROVIDER` | No code change needed |
| ColPali retrieval logic | `providers_external_milvus.py` | Two-stage ANN + MaxSim |
| Enable query caching | `.env` `RAG_CACHE_ENABLED=true` | Wired in `chat_service.py` |
| Enable reranking | `.env` `RAG_RERANK_ENABLED=true` | Wired in `chat_service.py` |
| Contextual chunk headers | `contextual_retrieval.py` | Call during document ingestion |
| Binary quantization | `colpali_quantization.py` | Use at index time for 32× storage savings |
| Token pooling | `token_pooling.py` | Use at index time for 50–67% vector reduction |

## RAG PIPELINE FLOW

```
User query
    │
    ▼
embed_dense_text()                          ← EmbeddingProvider
    │
    ▼
maybe_cache_get()  ── HIT ──────────────→  skip to evidence blocks
    │ MISS
    ▼
vector_search() + MaxSim rerank             ← VectorSearchProvider
    │
    ▼
_select_retrieval_candidates() → cut_score
    │
    ▼
maybe_rerank()     ── RAG_RERANK_ENABLED=false → no-op
    │
    ▼
maybe_cache_set()  ── RAG_CACHE_ENABLED=false  → no-op
    │
    ▼
evidence blocks (EvidenceBlocksProvider)    ← optional second stage
    │
    ▼
LLM with Evidence Ledger injected
```

## COLPALI ARCHITECTURE

The default provider (`milvus_colpali_patch_maxsim`) implements two-stage late-interaction retrieval:

1. **Candidate generation** — ANN search on mean query vector → top-N patch hits
2. **MaxSim rerank** — fetch all patches per candidate page, compute `sum_i max_j dot(q_i, d_j)`

### Optimisation modules (opt-in at index time)

| Module | Technique | Benefit |
|--------|-----------|---------|
| `colpali_quantization.py` | Sign binarisation → 128-bit packed int8 | 32× storage, 3.5× faster MaxSim |
| `token_pooling.py` | Hierarchical agglomerative clustering | 50–67% fewer vectors, ~98% accuracy |

Use `ColPaliBinaryQuantizer.max_sim_hamming()` instead of float dot-product when vectors are stored as binary.
Use `HierarchicalTokenPooler(pool_factor=2).pool_embeddings()` before inserting into Milvus.

## CONFIGURATION (ENV VARS)

### Provider selection
| Env Var | Default | Options |
|---------|---------|---------|
| `RAG_VECTOR_SEARCH_PROVIDER` | `milvus` | `milvus` / `milvus_colpali_patch_maxsim` / `local_npz` |
| `RAG_EMBEDDING_PROVIDER` | `httpx` | `httpx` |
| `RAG_METADATA_PROVIDER` | `layra_stack` | `layra_stack` / `layflow_data_dir` / `milvus_pages_sparse` / `jsonl` |
| `RAG_RETRIEVAL_MODE` | `dual_then_rerank` | `dense` / `hybrid` / `sparse_then_rerank` / `dual_then_rerank` |

### ColPali tuning
| Env Var | Default | Purpose |
|---------|---------|---------|
| `EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION` | `""` | Milvus collection of patch vectors |
| `EXTERNAL_MILVUS_COLPALI_CANDIDATE_PATCHES` | `200` | ANN candidates for page shortlist |
| `EXTERNAL_MILVUS_COLPALI_MAX_PAGES` | `50` | Max pages to MaxSim-rerank |
| `EXTERNAL_MILVUS_COLPALI_MAX_PATCHES_PER_PAGE` | `4096` | Patch cap per page |

### Semantic query cache (new)
| Env Var | Default | Purpose |
|---------|---------|---------|
| `RAG_CACHE_ENABLED` | `false` | Enable Redis semantic cache |
| `RAG_CACHE_TTL` | `3600` | Cache entry lifetime (seconds) |
| `RAG_CACHE_SIMILARITY` | `0.95` | Cosine threshold for cache hit |

### Post-retrieval reranking (new)
| Env Var | Default | Purpose |
|---------|---------|---------|
| `RAG_RERANK_ENABLED` | `false` | Enable reranking stage |
| `RAG_RERANK_TYPE` | `identity` | `identity` / `cross_encoder` / `cohere` |
| `RAG_RERANK_INITIAL_TOP_K` | `150` | Candidates retrieved before reranking |
| `RAG_RERANK_FINAL_TOP_K` | `20` | Results after reranking |
| `RAG_RERANK_CROSS_ENCODER_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | HF model for cross-encoder |

## ANTI-PATTERNS

- Never import providers directly in business logic — always go through `provider_registry.py`.
- Never call `milvus_client` directly — use `VectorDBClientWrapper` or the provider abstraction.
- Never commit API keys in workflow JSON exports (`api_key` / `apiKey` fields).
- Do not enable `RAG_CACHE_ENABLED` without a running Redis instance.
