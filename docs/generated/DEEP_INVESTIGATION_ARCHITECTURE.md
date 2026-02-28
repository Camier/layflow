# Deep Investigation: Layflow Architecture & Layout

**Generated:** 2026-02-26
**Status:** IMPORTANT - Comprehensive codebase analysis
**Purpose:** Complete architectural understanding for development and maintenance

---

## What Layflow Is

Layflow is an academic thesis writing assistant that uses LLM-powered workflows to:
- Generate structured thesis outlines
- Retrieve evidence from knowledge base via RAG
- Orchestrate multi-step reasoning pipelines
- Support pause/resume, checkpoint rollback, citation-grade evidence retrieval

It combines a FastAPI backend with a workflow engine that supports:
- Pause/resume execution
- Code node sandboxing
- Checkpoint-based rollback
- Citation-grade evidence retrieval

---

## 1. ROOT LEVEL ORGANIZATION

### Top-Level Directories

| Directory | Purpose |
|-----------|---------|
| `backend/` | Canonical FastAPI app, workflow engine, RAG pipeline, tests, backend tooling |
| `scripts/` | Operator entrypoints for service start, validation, smoke gates, bundle creation |
| `docs/` | Human-maintained operational and architecture documentation |
| `artifacts/` | Historical archives, manifests, scratch outputs (non-canonical) |
| `workflow_output/` | Generated run outputs with keep-list policy (non-canonical) |
| `datalab_extraction/` | Large extracted PDF corpora for Sceletium thesis research (66+ papers) |
| `model_weights/` | Local model weight/checkpoint storage (ColQwen2.5 variants) |
| `model_server/` | Model server configuration |
| `dist/` | Generated distribution bundle(s) (ephemeral, rebuild on demand) |
| `reports/` | Historical analysis notes (non-canonical) |
| `workflow_audit/` | Historical audit snapshots (non-canonical) |

### Root Configuration Files

| File | Purpose |
|------|---------|
| `.gitignore` | Ignores secrets, caches, model weights, generated outputs |
| `.env.example` | Template for required env vars (MongoDB, Redis, Milvus, CORS) |
| `pyrightconfig.json` | Python type checking configuration |
| `requirements.headless.txt` | Headless bundle dependencies |
| `requirements.headless_nodocker.txt` | Headless bundle dependencies (no Docker) |

### Root Documentation

| File | Purpose |
|------|---------|
| `README.md` | Canonical repository layout, architecture quickstart |
| `AGENTS.md` | Root-level AI agent coordination instructions |
| `OWNERSHIP.md` | Edit boundary rules (what to edit vs generated/non-canonical) |
| `SETUP_LOCAL_SERVICES.md` | Local service setup guide |

---

## 2. BACKEND DIRECTORY STRUCTURE

### Complete `backend/app/` Module Map

```
backend/app/
├── main.py                 # FastAPI bootstrap, lifespan, CORS, middleware wiring
├── __init__.py
│
├── api/                    # HTTP endpoints and routing (13 files, 2,890 lines)
│   ├── router.py           # Root API router
│   └── endpoints/          # Per-domain endpoint modules
│       ├── base.py         # Status endpoints
│       ├── chat.py         # Chat/LLM handling
│       ├── chatflow.py     # Chatflow endpoints
│       ├── config.py       # Runtime/model config API
│       ├── eval.py         # Evaluation API
│       ├── health.py       # Liveness/readiness checks
│       ├── knowledge_base.py # KB/file management
│       ├── sse.py          # Server-sent events for workflow progress
│       ├── thesis.py       # Thesis workflow domain endpoints
│       └── workflow.py     # Workflow execute/resume/inspect/cancel
│
├── common/                 # Shared runtime helpers (11 files, 1,181 lines)
│   ├── error_handlers.py   # App error handlers
│   ├── ids.py              # ID generation utilities
│   ├── middlewares.py      # HTTP middleware
│   ├── prometheus_metrics.py # Prometheus instrumentation
│   ├── task_queue.py       # Task queue management (731 lines)
│   ├── thesis_urls.py      # URL helpers for thesis
│   ├── timezone.py         # Timezone utilities
│   ├── types.py            # Shared type definitions
│   ├── unoconverter.py     # Document conversion
│   └── validation.py       # Input validation
│
├── core/                   # Config, LLM, RAG providers (39 files, 8,296 lines)
│   ├── config.py           # Main config loader
│   ├── circuit_breaker.py  # Circuit breaker wrappers
│   ├── corpus_qa_auditor.py # QA auditing (695 lines)
│   ├── embeddings.py       # Embedding helpers
│   ├── exceptions.py       # App exceptions
│   ├── logging.py          # Logging setup
│   ├── utils.py            # Core utilities
│   ├── config/             # Configuration modules
│   │   ├── base.py         # Base settings
│   │   ├── database.py     # Database config
│   │   ├── main.py         # Main config
│   │   ├── rag.py          # RAG config
│   │   └── workflow.py     # Workflow config
│   ├── llm/                # LLM integration
│   │   ├── chat_service.py # Unified chat service (1,513 lines)
│   │   ├── param_normalizers.py
│   │   ├── base/           # LLM client base
│   │   └── context/        # Chat context handling
│   └── rag/                # RAG provider plumbing
│       ├── interfaces.py   # RAG interfaces (723 lines)
│       ├── provider_registry.py
│       ├── providers*.py   # Multiple provider implementations
│       ├── rag_pipeline.py
│       ├── reranking_pipeline.py
│       └── retrieval_params.py
│
├── db/                     # Data access layer (18 files, 4,358 lines)
│   ├── cache.py            # Caching layer
│   ├── db_utils.py         # DB utilities
│   ├── milvus.py           # Milvus vector DB (987 lines)
│   ├── milvus_strategies.py # Milvus query strategies (690 lines)
│   ├── mongo.py            # MongoDB connection
│   ├── redis.py            # Redis connection
│   ├── vector_db.py        # Vector DB abstraction
│   └── repositories/       # Repository pattern
│       ├── base.py
│       ├── chatflow.py
│       ├── conversation.py
│       ├── eval.py
│       ├── file.py
│       ├── knowledge_base.py (484 lines)
│       ├── model_config.py
│       └── workflow.py
│
├── engine/                 # Workflow execution runtime (15 files, 3,701 lines)
│   ├── workflow_engine.py  # Main orchestration loop (940 lines)
│   ├── graph.py            # Workflow graph topology
│   ├── sandbox.py          # Sandboxed code execution
│   ├── mcp_tools.py        # MCP tool bridge
│   ├── code_scanner.py     # Static safety checks
│   ├── llm_service.py      # LLM service (776 lines)
│   ├── rag_adapter.py      # RAG adapter (631 lines)
│   ├── components/         # Engine components
│   │   ├── checkpoint_manager.py
│   │   ├── constants.py
│   │   └── llm_client.py
│   └── utils/              # Engine utilities
│       ├── safe_parse.py
│       └── utils.py
│
├── eval/                   # Evaluation framework (8 files, 1,531 lines)
│   ├── dataset.py          # Dataset handling
│   ├── gate.py             # Evaluation gates
│   ├── labeler.py          # Labeling utilities
│   ├── metrics.py          # Metrics computation
│   ├── query_generator.py  # Query generation
│   ├── runner.py           # Evaluation runner (483 lines)
│   └── types.py            # Eval type definitions
│
├── framework/              # App bootstrap (2 files, 134 lines)
│   └── app_framework.py    # FastAPI framework wiring
│
├── models/                 # Domain models (7 files, 386 lines)
│   ├── chatflow.py
│   ├── conversation.py
│   ├── knowledge_base.py
│   ├── model_config.py
│   ├── shared.py
│   └── workflow.py
│
├── retrieval/              # Evidence/retrieval (16 files, 4,090 lines)
│   ├── evidence_ledger.py  # Evidence assembly (1,212 lines)
│   ├── citation_integrity.py
│   ├── convert_file.py     # File conversion
│   ├── evidence_assets.py
│   ├── extraction_context.py
│   ├── get_embedding.py    # Embedding providers
│   ├── message.py
│   ├── thesis_images.py
│   ├── utils.py            # Path/metadata helpers (486 lines)
│   └── evidence/           # Evidence sub-module
│       ├── anchor.py
│       ├── cache.py
│       ├── geometry.py
│       └── models.py
│
├── schemas/                # API schemas (2 files, 23 lines)
│   └── chat_responses.py
│
└── workflow_assets/        # SSOT workflow assets (32 files, 1,434 lines)
    ├── templates/          # Workflow JSON templates
    │   ├── workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
    │   ├── workflow_THESIS_OUTLINE_ADDICTIONS_v1.json
    │   └── test_minimal.json
    ├── thesis_blueprint_minutieux/  # Detailed blueprint
    │   ├── code_nodes/     # Python code nodes (19 files)
    │   └── prompts/        # Prompt templates (8 files)
    └── thesis_blueprint_v3/ # Blueprint v3 variant
        ├── code_nodes/     # Python code nodes (11 files)
        ├── prompts/        # Prompt templates (10 files)
        └── deploy_v3.py    # Deployment script
```

### Backend Auxiliary Directories

```
backend/
├── rag_proxy/              # Companion FastAPI RAG service
│   ├── app.py              # RAG proxy app (831 lines)
│   └── requirements.txt
├── tools/                  # Backend-local Python tools
│   ├── run_workflow_headless.py
│   └── inspect_data_sources.py
├── tests/                  # Test suite (6 test files)
│   ├── test_workflow_templates_validate.py
│   ├── test_chat_service_contract.py
│   ├── test_workflow_engine_contract.py
│   ├── test_query_retrieval_contract.py
│   ├── test_policy_no_test_doubles.py
│   └── test_colpali_quantization.py
└── data/                   # Backend-local data
    ├── corpus/
    ├── experiments/
    ├── figures/
    ├── logs/
    ├── metadata/
    ├── notes/
    └── pdfs/
```

### Module Statistics

| Module | Files | Lines | % of Total |
|--------|-------|-------|------------|
| `core/` | 39 | 8,296 | **27%** |
| `db/` | 18 | 4,358 | 14% |
| `retrieval/` | 16 | 4,090 | 13% |
| `engine/` | 15 | 3,701 | 12% |
| `api/` | 13 | 2,890 | 9% |
| `eval/` | 8 | 1,531 | 5% |
| `workflow_assets/` | 32 | 1,434 | 5% |
| `common/` | 11 | 1,181 | 4% |
| `models/` | 7 | 386 | 1% |
| `schemas/` | 2 | 23 | <1% |
| **Total backend** | ~165 | **30,577** | 100% |

---

## 3. WORKFLOW ENGINE INTERNALS

### Execution Model

```
+-------------------+     +------------------+     +------------------+
| WorkflowEngine    |---->| WorkflowGraph    |---->| TreeNode         |
| (orchestrator)    |     | (DAG builder)    |     | (node instances) |
+-------------------+     +------------------+     +------------------+
         |                        |
         v                        v
+-------------------+     +------------------+
| WorkflowLLMService|     | CodeSandbox      |
| (VLM node calls)  |     | (subprocess exec)|
+-------------------+     +------------------+
         |
         v
+-------------------+
| ChatService       |
| (unified RAG/LLM) |
+-------------------+
```

### Graph Traversal (workflow_engine.py:413-627)

```
execute_workflow(node)
    │
    ├─► check_cancellation()              # Redis status check
    ├─► if node already executed: return
    ├─► wait for parent nodes
    ├─► if skip_nodes: mark children skip
    │
    ├─► BREAKPOINT CHECK (line 467-474)
    │       if breakpoint and not debug_skip:
    │           _send_pause_event()
    │           break_workflow = True
    │           return
    │
    ├─► NODE TYPE DISPATCH:
    │   ├─► loop:     handle_loop() → recursive execute_workflow(loop_body)
    │   ├─► condition: handle_condition() → safe_eval(), execute matching children
    │   ├─► code:     execute_node() → sandbox.execute()
    │   └─► vlm:      execute_node() → WorkflowLLMService.execute_vlm_node()
    │
    ├─► checkpoint_manager.save_checkpoint()
    └─► _execute_children() (parallel, max 3 concurrent)
```

### Pause/Resume Mechanism

- **Pause triggers**: breakpoints (debug mode), VLM input nodes (`isChatflowInput=True`)
- **State serialization**: `save_state()` (line 131-146) stores to Redis:
  - `global_variables`, `execution_status`, `execution_stack`, `loop_index`, `context`, `nodes`, `edges`
- **Resume**: `start(debug_resume=True, input_resume=True)` pops from `execution_stack` and continues

### Sandbox Execution Model (sandbox.py)

```python
# Code is written to temp file and executed via subprocess
# Input variables injected as Python globals
# Output parsed via marker: "####Global variable updated####"

async def execute(self, code, inputs, ...):
    _write_script(script_path, code, inputs)
    proc = subprocess.run(["python", script_path], capture_output=True, timeout=timeout)
    # Parse output for variable updates
```

**Security**: `CodeScanner` validates code before execution; restricted builtins in `safe_eval()`.

### Checkpoint/Rollback

- Checkpoints saved at: condition gates, loop completions, before node execution
- Stored in Redis with 24h TTL
- `rollback_to_checkpoint()` restores: `global_variables`, `execution_status`, `loop_index`, `execution_stack`, `context`

---

## 4. WORKFLOW ASSETS STRUCTURE

### Template Schema

```json
{
  "start_node": "node_start",
  "nodes": [
    {"id": "node_start", "type": "start", "data": {"name": "Start"}},
    {"id": "node_code", "type": "code", "data": {"name": "...", "code": "..."}},
    {"id": "node_vlm", "type": "vlm", "data": {
      "prompt": "...",
      "modelConfig": {...},
      "isChatflowInput": false,
      "require_json_object": true,
      "required_keys": ["key1", "key2"]
    }},
    {"id": "node_condition", "type": "condition", "data": {"conditions": {"0": "var > 5"}}},
    {"id": "node_loop", "type": "loop", "data": {"loopType": "count", "maxCount": 10}}
  ],
  "edges": [
    {"id": "e1", "source": "node_start", "target": "node_code"},
    {"id": "e2", "source": "node_loop", "target": "node_next", "sourceHandle": "loop_next"}
  ],
  "global_variables": {"input_var": "value"}
}
```

### Code Nodes Pattern

```python
# thesis_blueprint_minutieux/code_nodes/accumulate_kb_map.py

def main(inputs):
    import json
    from app.engine.utils.safe_parse import safe_parse

    kb_map = inputs.get("kb_map", {...})
    # Process data...

    # Output convention: Update global variables
    print("####Global variable updated####")
    print(f"kb_map = {json.dumps(kb_map)}")
```

**Output convention**: Print `####Global variable updated####` followed by `key = value` lines to update `global_variables`.

### Prompts Organization

```
thesis_blueprint_minutieux/prompts/
├── 1_requirements_builder.txt
├── 2_seed_axes_and_queries.txt
├── 3_kb_retrieve_extract_axis_map.txt
├── 4_macro_outline_generator.txt
├── 5_micro_outline_for_chapter.txt
├── 6_retrieve_sources_for_subsection.txt
├── 7_coherence_and_narrative_check.txt
└── 8_human_review_gate.txt

# French-language, Jinja-style templates: {{thesis_topic}}
```

---

## 5. RETRIEVAL MODULE

### Evidence Ledger Flow

```
                    +------------------+
                    | Milvus Hits      |
                    | (block-level)    |
                    +------------------+
                            │
                            ▼
+------------------+  ledger_from_milvus_hits()  +------------------+
| EvidenceLedger   │<───────────────────────────│ EvidenceItem[]   │
│ - query          │                            │ - evidence_id    │
│ - items[]        │                            │ - anchor_id      │
│ - relations[]    │                            │ - file_id/page/block_id |
+------------------+                            │ - text/html      │
        │                                       │ - bbox/score     │
        ▼                                       +------------------+
+------------------+
| pair_figures_    │  ◄── DataLab chunks.jsonl (on-disk)
| with_captions()  │
+------------------+
        │
        ▼
+------------------+     +------------------+
| format_ledger_   │ OR  | format_ledger_   │
| for_prompt()     │     │ markdown()       │
│ [E##] citations  │     │ Markdown with refs│
+------------------+     +------------------+
```

### Anchor ID Format

```python
def make_anchor_id(file_id: str, page_number: int, block_id: str) -> str:
    return f"{file_id}::p{page_number}::{block_id}"
    # Example: "doc123::p42::block_5"
```

### Citation System

- Each `EvidenceItem` has stable `anchor_id` for citation tracking
- `format_ledger_for_prompt()` creates compact `[E##]` citation format
- Relations track figure->caption and table->caption pairings

---

## 6. CHAT SERVICE STRUCTURE

### Execution Flow (chat_service.py - 1513 lines)

```
ChatService.create_chat_stream()
    │
    ├─► MODE DETECTION: is_workflow vs RAG
    │   - Workflow: model_config provided as parameter
    │   - RAG: model_config fetched from MongoDB via conversation_id
    │
    ├─► PARAMETER NORMALIZATION (param_normalizers.py)
    │   - temperature, max_length, top_P, top_K, score_threshold
    │
    ├─► HISTORY LOADING (find_depth_parent_mesage)
    │
    ├─► RAG RETRIEVAL (if bases provided):
    │   ├─► get_embedding_provider().embed_dense_text()
    │   ├─► get_vector_search_provider().search()
    │   ├─► get_metadata_provider().get_page_previews()
    │   ├─► get_evidence_blocks_provider().retrieve()
    │   └─► maybe_rerank() / maybe_cache_get()
    │
    ├─► OPENAI STREAMING:
    │   client.chat.completions.create(stream=True, ...)
    │
    └─► YIELD SSE CHUNKS:
        {"type": "text", "data": "..."}
        {"type": "thinking", "data": "..."}
        {"type": "file_used", "data": [...]}
        {"type": "token", "data": {...}}
```

### Key Responsibilities

1. **Unified interface**: Both RAG chat and workflow VLM nodes
2. **Provider abstraction**: Pluggable embeddings, vector search, metadata
3. **Context assembly**: System prompt + history + RAG hits + user images
4. **Streaming output**: SSE-formatted JSON chunks
5. **Performance profiling**: Timing metrics for embed/search/meta/minio

---

## 7. RAG PIPELINE

### Provider Registry

```
+-------------------+     +----------------------+
| get_embedding_    │────►| HttpxEmbeddingProvider│
| provider()        │     +----------------------+
+-------------------+
+-------------------+     +----------------------+
| get_vector_search │────►| MilvusVectorSearchProvider │
| _provider()       │     | MilvusColPaliPatchMaxSimProvider │
+-------------------+     | LocalNpzVectorSearchProvider │
+-------------------+     +----------------------+
| get_metadata_     │────►| LayraStackMetadataProvider │
| provider()        │     | LayflowDataDirMetadataProvider │
+-------------------+     | MilvusPagesSparseMetadataProvider │
                          | JsonlExtractionMetadataProvider │
                          +----------------------+
```

### Provider Types

```python
class EmbeddingProvider(Protocol):
    async def embed_dense_text(texts: list[str]) -> Any
    async def embed_sparse_text(texts: list[str]) -> Any

class VectorSearchProvider(Protocol):
    async def base_exists(base_id: str) -> bool
    async def search(base_id: str, data: Any, top_k: int) -> list[VectorSearchHit]

class MetadataProvider(Protocol):
    async def get_page_previews(refs: list[tuple[str,str,int]]) -> dict
    async def get_hit_asset_info(hits: list[VectorSearchHit]) -> list[HitAssetInfo]

class EvidenceBlocksProvider(Protocol):
    async def retrieve(...) -> list[EvidenceBlockHit]
```

### RAG Pipeline Enhancements

- **Semantic Query Cache**: `maybe_cache_get()`, `maybe_cache_set()`
- **Reranking**: `maybe_rerank()` with cross-encoder or Cohere support
- Configuration via env vars: `RAG_CACHE_ENABLED`, `RAG_RERANK_ENABLED`, etc.

---

## 8. ARCHITECTURAL BOUNDARIES

### Canonical vs Generated Paths

| Path Type | Directories | Editable |
|-----------|-------------|----------|
| **Canonical** | `backend/`, `scripts/`, `docs/` | YES |
| **Generated** | `dist/layflow-headless/` | NO (rebuild from source) |
| **Output** | `workflow_output/` (keep-list only) | NO |
| **Archive** | `artifacts/` | NO |
| **Data** | `datalab_extraction/`, `model_weights/` | NO |

### Module Ownership

| Change Target | Edit Location |
|---------------|---------------|
| Runtime bug in node execution, loops, pause/resume | `backend/app/engine/` |
| Workflow JSON/prompt/blueprint adjustment | `backend/app/workflow_assets/` |
| Retrieval quality, citation anchors, evidence formatting | `backend/app/retrieval/` + `backend/app/core/rag/` |
| Service startup or operator UX | `scripts/` |
| Architecture/runbook policy | `docs/` |

---

## 9. DOCUMENTATION PATTERN (Distinctive Strength)

### AGENTS.md Distribution (24 files)

AGENTS.md files provide AI agent coordination instructions at each directory level:

| Location | Purpose |
|----------|---------|
| `/AGENTS.md` | Root-level coordination |
| `/backend/AGENTS.md` | Backend coordination |
| `/backend/app/AGENTS.md` | App package coordination |
| `/backend/app/api/AGENTS.md` | API module rules |
| `/backend/app/core/AGENTS.md` | Core module rules |
| `/backend/app/engine/AGENTS.md` | Engine module rules |
| `/backend/app/db/AGENTS.md` | DB module rules |
| Per-module AGENTS.md | Module-specific rules |

### README Distribution (61 files)

Every major directory has a README.md explaining its purpose and contents.

---

## 10. SCRIPTS & TOOLS

### Primary Shell Scripts

| Script | Purpose |
|--------|---------|
| `scripts/headless.sh` | Headless workflow validate/run/resume/inspect wrapper |
| `scripts/workflow_ctl.sh` | Inspect/resume/cancel helpers for paused workflows |
| `scripts/project_status.sh` | Local readiness snapshot (env + service reachability) |
| `scripts/docs_status.sh` | Docs/config drift markers scan |
| `scripts/release_smoke.sh` | Non-destructive release preflight checks |
| `scripts/build_headless_bundle.sh` | Rebuilds `dist/layflow-headless/` from canonical source |
| `scripts/run_model_server.sh` | Launch model server |
| `scripts/run_rag_proxy.sh` | Launch RAG proxy |
| `scripts/run_litellm_proxy.sh` | Launch LiteLLM proxy (disabled by default) |

### Script Library (`scripts/lib/`)

| Script | Purpose |
|--------|---------|
| `scripts/lib/env.sh` | Shared shell helpers for micromamba env detection |
| `scripts/lib/redis.sh` | Redis host/port parsing and health checks |
| `scripts/lib/workflows.sh` | Workflow-related helpers |

---

## 11. DATA FLOW BETWEEN MODULES

```
User Request (WebSocket/HTTP)
        │
        ▼
+-------------------+
| FastAPI Endpoint  │
+-------------------+
        │
        ▼
+-------------------+     +------------------+
| WorkflowEngine    │────►│ Redis (state/    │
|                   │     │ events/checkpts) │
+-------------------+     +------------------+
        │
        ├──────────────────────┐
        ▼                      ▼
+-------------------+  +------------------+
| CodeSandbox       │  | WorkflowLLMService│
| (subprocess)      │  +------------------+
+-------------------+          │
                               ▼
                       +------------------+
                       | ChatService      │
                       +------------------+
                               │
            ┌──────────────────┼──────────────────┐
            ▼                  ▼                  ▼
     ┌────────────┐    ┌────────────┐    ┌────────────┐
     │ Embedding  │    │ Vector     │    │ Metadata   │
     │ Provider   │    │ Search     │    │ Provider   │
     └────────────┘    └────────────┘    └────────────┘
            │                  │                  │
            ▼                  ▼                  ▼
     ┌─────────────────────────────────────────────────┐
     │ Milvus / MongoDB / MinIO / FileSystem           │
     └─────────────────────────────────────────────────┘
                               │
                               ▼
                       +------------------+
                       | EvidenceLedger   │
                       │ (citation-grade) │
                       +------------------+
```

---

## 12. LARGEST FILES (Refactoring Candidates)

| File | Lines | Issue |
|------|-------|-------|
| `core/llm/chat_service.py` | 1,513 | God class: RAG + LLM + streaming + persistence |
| `retrieval/evidence_ledger.py` | 1,212 | Complex evidence assembly logic |
| `db/milvus.py` | 987 | Vector DB operations |
| `engine/workflow_engine.py` | 940 | Main orchestration loop |
| `rag_proxy/app.py` | 831 | Standalone RAG service |
| `engine/llm_service.py` | 776 | LLM service wrapper |
| `common/task_queue.py` | 731 | Task queue management |
| `core/rag/interfaces.py` | 723 | RAG interfaces |

---

## 13. RISK LIST: Top 5 Areas Likely to Break

| Area | File:Lines | Risk |
|------|------------|------|
| **Checkpoint/State Serialization** | `workflow_engine.py:131-163` | Complex nested state with TreeNode refs; deserialization failures on resume, state corruption during rollback |
| **Code Node Output Parsing** | `workflow_engine.py:789-819` | Relies on string marker `####Global variable updated####`; malformed output, encoding issues break variable updates |
| **JSON Repair in VLM Nodes** | `llm_service.py:316-392` | Multiple repair strategies (escape chars, LLM-based); repair can introduce hallucinations, missing required keys still fail |
| **Provider Registry Singleton Cache** | `provider_registry.py:44-168` | `@lru_cache(maxsize=1)` - once created, provider persists; concurrent workflow runs share cached providers; config changes not picked up |
| **RAG Settings Singleton Mutation** | `workflow_engine.py:747-762` | Runtime RAG settings written to global `settings` object; concurrent headless runs interfere with each other's RAG parameters |

---

## 14. KEY ORGANIZATIONAL ISSUES

1. **`schemas/` underutilized** (23 lines) - Most API responses are inline dicts
2. **`models/` sparse** (386 lines) - Domain models defined inline in repositories
3. **Two blueprint variants** - `thesis_blueprint_minutieux/` and `thesis_blueprint_v3/` overlap
4. **Root-level `data/`** - Transitional path alongside `backend/data/`
5. **`chat_service.py` god class** - 1,513 lines with multiple responsibilities
6. **`evidence_ledger.py` complexity** - 1,212 lines of evidence assembly logic

---

## 15. RECOMMENDATIONS

| Priority | Issue | Action |
|----------|-------|--------|
| P0 | `chat_service.py` god class | Split into RAGRetrieval, LLMStreaming, Persistence services |
| P0 | `evidence_ledger.py` complexity | Extract evidence assembly into submodules |
| P1 | `schemas/` underutilized | Create typed Pydantic response models |
| P1 | `models/` sparse | Centralize domain models from repositories |
| P2 | Blueprint variants | Consolidate or clearly differentiate |
| P2 | Root `data/` directory | Remove transitional path |

---

## 16. VALIDATION COMMANDS

```bash
# 1. Verify documentation is up-to-date
./scripts/docs_status.sh --strict

# 2. Validate canonical workflow template parses correctly
scripts/headless.sh validate --workflow backend/app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json

# 3. Run backend test suite
cd /LAB/@thesis/layflow/backend && PYTHONPATH=. pytest -q tests/

# 4. Check project readiness (services + env)
./scripts/project_status.sh

# 5. Generate ASCII map of workflow template
python scripts/render_workflow_ascii.py backend/app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```

---

*This document is generated from comprehensive codebase analysis and should be updated when significant architectural changes are made.*
