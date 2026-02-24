# Database Layer

Persistence layer with strategy-pattern retrieval, repository-based CRUD, and circuit-breaker protection.

## STRUCTURE

```
db/
├── milvus.py              # MilvusManager — 880 LOC, core vector search
├── milvus_strategies.py   # RetrievalStrategy ABC + 4 implementations
├── vector_db.py           # VectorDBClientWrapper (thin facade)
├── mongo.py               # Motor (async MongoDB) singleton
├── redis.py               # Redis connection
├── cache.py               # Redis-backed caching layer
├── miniodb.py             # MinIO object storage (PDF/image assets)
├── db_utils.py            # Shared DB utilities
└── repositories/          # MongoDB repository layer
    ├── base.py            # BaseRepository — generic async CRUD
    ├── repository_manager.py # DI container (lazy property instantiation)
    ├── knowledge_base.py  # KB CRUD + cascade file delete (485 LOC)
    ├── conversation.py    # Chat conversation persistence
    ├── file.py            # File metadata tracking
    ├── model_config.py    # LLM config per-user
    ├── workflow.py        # Workflow + Node repositories
    ├── chatflow.py        # Chatflow persistence
    └── eval.py            # Evaluation dataset/run storage
```

## WHERE TO LOOK

| Task | File | Notes |
|------|------|-------|
| Add retrieval mode | `milvus_strategies.py` | Subclass `RetrievalStrategy`, register in `_get_strategy()` |
| Add a new MongoDB collection | `repositories/` | Create repo extending `BaseRepository`, register in `RepositoryManager` |
| Modify search scoring | `milvus_strategies.py` | Each strategy has `_process_candidate_scores()` |
| Change vector index params | `milvus.py` | `create_collection()` uses `settings.hnsw_m`, `settings.hnsw_ef_construction` |
| Debug search latency | `milvus_strategies.py` | All strategies return `timing_stats` dict with breakdown |
| MinIO pre-signed URLs | `miniodb.py` | **Gotcha**: falls back to localhost if `MINIO_PUBLIC_URL` unset |

## CONVENTIONS

- **Strategy pattern**: `MilvusManager._get_strategy()` selects strategy by `settings.rag_retrieval_mode` (`dense`, `hybrid`, `sparse_then_rerank`, `dual_then_rerank`).
- **Circuit breakers**: All Milvus calls wrapped with `@vector_db_circuit` (from `app.core.circuit_breaker`).
- **Retry logic**: Milvus search uses `tenacity` — 3 attempts, exponential backoff 2-30s.
- **Thread safety**: `MilvusManager` uses `threading.Lock` for collection loading.
- **Repository DI**: `RepositoryManager` lazily instantiates repos via `@property`. Access via `get_repository_manager()`.
- **BaseRepository**: Convention-based collection naming — class name minus "Repository", lowercased.
- **Cascade deletes**: `KnowledgeBaseRepository` and `ConversationRepository` inject sibling repos for cascading.

## ANTI-PATTERNS

- Never call `milvus_client` directly — use `VectorDBClientWrapper` or `MilvusManager`.
- Never instantiate repositories directly — always go through `RepositoryManager`.
