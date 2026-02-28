# Layflow Workflow Stack Map

> **Generated**: 2026-02-21  
> **Purpose**: Audit of the complete workflow stack architecture with call graphs, dependencies, and test associations.

---

## Overview

The Layflow workflow system is a DAG-based execution engine with:
- **Graph building**: `WorkflowGraph` validates and builds DAGs
- **Orchestration**: `WorkflowEngine` traverses nodes, manages state, checkpoints
- **Code execution**: Docker/host sandbox with security scanning
- **LLM integration**: Unified `ChatService` for VLM nodes with RAG
- **RAG pipeline**: Multi-stage retrieval with evidence ledger
- **State management**: Redis-backed checkpoints and event streaming

---

## Maillon Mapping Table

| Maillon | File(s) | Inputs | Outputs | Dependencies | Tests |
|---------|----------|--------|---------|--------------|-------|
| **A. API Workflow** | `app/api/endpoints/workflow.py` | `Workflow` JSON (nodes, edges, global_variables) | Task ID, queued status | `WorkflowEngine`, Redis | N/A (API) |
| **B. Graph (DAG)** | `app/engine/graph.py` | nodes, edges, start_node | `WorkflowGraph` with validated TreeNodes | None | `test_workflow_engine_contract.py` |
| **C. Engine** | `app/engine/workflow_engine.py` | nodes, edges, globals, task_id | Execution results, events | Graph, Sandbox, LLM, RAG, Redis | `test_workflow_engine_contract.py` |
| **D. Sandbox** | `app/engine/sandbox.py` | code, inputs, pip | stdout, stderr, variable updates | CodeScanner, Docker/host | N/A (integration) |
| **E. Security Scanner** | `app/engine/code_scanner.py` | code string | `{safe: bool, issues: []}` | ast module | `test_workflow_engine_contract.py` |
| **F. LLM Integration** | `app/core/llm/chat_service.py` + `app/engine/llm_service.py` | prompts, model_config | Streaming chunks, variable updates | Vector DB, Evidence Ledger | `test_chat_service_contract.py` |
| **G. RAG Pipeline** | `app/engine/rag_adapter.py` + `app/retrieval/*` + `app/db/*` | queries, top_k | context, evidence blocks | Milvus (`colpali_kanna_128`), MongoDB, Redis | N/A |
| **H. Templates SSOT** | `app/workflow_assets/templates/*.json` | N/A (static files) | Workflow JSON schemas | Graph validation | `test_workflow_templates_validate.py` |

---

## Call Graph

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           API Layer (workflow.py)                           │
│  POST /execute → validates → enqueues to Redis Stream → returns task_id    │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                       WorkflowEngine (orchestrator)                         │
│  __aenter__ → get_graph() → start() → execute_workflow()                  │
│         │                │              │              │                    │
│         ▼                ▼              ▼              ▼                    │
│  ┌──────────────┐  ┌──────────┐  ┌─────────────┐  ┌──────────────┐       │
│  │Sandbox init  │  │Graph     │  │execute_node │  │Checkpoint    │       │
│  │(Docker/Host) │  │build/val │  │dispatch     │  │manager       │       │
│  └──────────────┘  └──────────┘  └─────────────┘  └──────────────┘       │
└─────────────────────────────────┬───────────────────────────────────────────┘
                                  │
          ┌───────────────────────┼───────────────────────┐
          │                       │                       │
          ▼                       ▼                       ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│   Code Node     │  │    VLM Node     │  │  Condition/Loop │
│                 │  │                 │  │     Nodes       │
│ 1. CodeScanner │  │ 1. WorkflowLLM  │  │                 │
│ 2. Sandbox.exec│  │ 2. ChatService  │  │ safe_eval()     │
│ 3. Parse output│  │ 3. RAG adapter  │  │ handle_condition│
└─────────────────┘  └─────────────────┘  └─────────────────┘
          │                       │                       │
          └───────────────────────┼───────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          Supporting Services                                │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐   │
│  │CodeScanner   │  │ChatService   │  │RAGAdapter    │  │CheckpointMgr │   │
│  │(AST/Regex)   │  │(Streaming)   │  │(Milvus)      │  │(Redis)       │   │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Detailed Maillon Specifications

### Maillon A — API Workflow (`app/api/endpoints/workflow.py`)

**Files**: 414 lines
- `POST /execute` — Queue workflow async
- `POST /test_code` — Sync code test
- `POST /test_condition` — Sync condition test
- CRUD for workflow persistence

**Inputs**:
```python
class Workflow(BaseModel):
    username: str
    nodes: list[Node]
    edges: list[Edge]
    start_node: str
    global_variables: dict
    breakpoints: list[str]
    # ... more fields
```

**Outputs**:
```python
{"code": 0, "task_id": "uuid", "msg": "Task queued"}
```

**Dependencies**: `WorkflowEngine`, Redis, `task_queue.py`

---

### Maillon B — Graph (`app/engine/graph.py`)

**Files**: 279 lines (`TreeNode`, `WorkflowGraph`)

**Inputs**:
- `nodes`: List of node dicts with `id`, `type`, `data`
- `edges`: List of edge dicts with `source`, `target`, `sourceHandle`
- `start_node`: Entry point node ID

**Outputs**:
- Validated `WorkflowGraph` with `TreeNode` instances
- `_instances` registry (singleton pattern per node_id)

**Key Classes**:
```python
class TreeNode:
    __slots__ = [
        "node_id", "node_type", "data",
        "children", "loop_info", "parents",
        "loop_next", "loop_parent", "condition",
        "loop_last", "loop_children", "debug_skip", "input_skip"
    ]
```

**Validation Rules**:
1. Reference validation — all edges point to existing nodes
2. Hierarchy validation — no cross-hierarchy connections
3. Cycle detection — DFS with 3-color marking
4. Loop boundaries — single entry/exit enforcement

**Dependencies**: None (pure logic)

**Tests**: `test_workflow_engine_contract.py::test_graph_*`

---

### Maillon C — Engine (`app/engine/workflow_engine.py`)

**Files**: 939 lines (`WorkflowEngine`)

**Inputs**:
```python
WorkflowEngine(
    username, nodes, edges, global_variables,
    start_node, task_id, breakpoints,
    debug_resume, input_resume
)
```

**Outputs**:
- Execution results per node
- Global variables updated
- Events via Redis SSE
- Checkpoints in Redis

**Key Methods**:
| Method | Purpose |
|--------|---------|
| `start()` | Entry point, processes execution_stack |
| `execute_workflow(node)` | Recursive DAG traversal |
| `execute_node(node)` | Dispatch by node_type |
| `handle_condition(node)` | Evaluate expressions |
| `handle_loop(node)` | Manage iterations |
| `safe_eval(expr)` | Secure expression eval |
| `save_state()` / `load_state()` | Checkpoint management |

**Dependencies**: Graph, Sandbox, LLM, RAG, Redis, CodeScanner

**Tests**: `test_workflow_engine_contract.py`

---

### Maillon D — Sandbox (`app/engine/sandbox.py`)

**Files**: 616 lines (`CodeSandbox`, `HostCodeSandbox`)

**Inputs**:
```python
await sandbox.execute(
    code="def main(inputs): ...",
    inputs={"var": "value"},
    pip={"numpy": "1.24.0"},  # optional
    timeout=3600
)
```

**Outputs**:
```python
{"result": "stdout content with ####Global variable updated#### markers"}
```

**Two Backends**:

| Backend | Class | Security | Notes |
|---------|-------|----------|-------|
| Docker | `CodeSandbox` | Memory 256m, CPU 50%, non-root | Default |
| Host | `HostCodeSandbox` | **NONE** | Requires `ALLOW_HOST_SANDBOX=1` |

**Activation**:
```bash
export LAYRA_CODE_SANDBOX=host  # Force host execution
export ALLOW_HOST_SANDBOX=1     # Bypass security warning
```

**Dependencies**: Docker SDK, CodeScanner

---

### Maillon E — Security Scanner (`app/engine/code_scanner.py`)

**Files**: 91 lines (`CodeScanner`)

**Scan Results**:
```python
{"safe": True/False, "issues": ["pattern:line", ...]}
```

**Forbidden Patterns** (regex):
| Category | Patterns |
|----------|----------|
| Shell | `os.system()`, `subprocess.*` |
| Code injection | `eval()`, `exec()`, `compile()` |
| Dynamic imports | `__import__()`, `importlib` |
| File I/O | `open()`, `file()`, `os.remove`, `shutil.rmtree` |
| Network | `socket.*` |
| Permissions | `os.chmod()`, `os.chown()` |

**Integration**:
- Condition evaluation: `safe_eval()` before eval
- Code nodes: `scanner.scan_code()` before sandbox

**Dependencies**: `ast` module

**Tests**: `test_workflow_engine_contract.py::test_code_scanner_*`

---

### Maillon F — LLM Integration

**Files**:
- `app/core/llm/chat_service.py` (1487 lines) — Unified service
- `app/engine/llm_service.py` (764 lines) — Workflow-specific wrapper

**Inputs**:
```python
# VLM Node data
{
    "vlmInput": "Template with {{vars}}",
    "prompt": "System prompt",
    "modelConfig": {
        "model_name": "deepseek-chat",
        "model_url": "http://localhost:4000/v1",
        "temperature": 0.7,
        "max_length": 4096
    },
    "useChatHistory": bool,
    "mcpUse": {...}
}
```

**Streaming Events** (workflow mode):
```python
yield '{"type": "text", "data": "chunk", "message_id": "..."}'
yield '{"type": "thinking", "data": "reasoning", "message_id": "..."}'
yield '{"type": "file_used", "data": [...], "message_id": "..."}'
yield '{"type": "token", "total_token": N, ...}'
```

**Key Features**:
- Circuit breaker (`@llm_service_circuit`)
- Exponential backoff (3 retries)
- JSON repair with LLM fallback
- MCP tool integration
- RAG injection in prompts

**Dependencies**: OpenAI-compatible APIs, Vector DB, Evidence Ledger

**Tests**: `test_chat_service_contract.py`

---

### Maillon G — RAG Pipeline

**Files**:
- `app/engine/rag_adapter.py` — Workflow RAG integration
- `app/retrieval/evidence_ledger.py` — Citation-grade evidence
- `app/db/milvus.py` — Vector DB with 5 strategies
- `app/db/vector_db.py` — Abstraction layer

**Two-Stage Retrieval**:

```
Query → Embedding → [Stage 1: Page-level] → [Stage 2: Block-level] → Evidence Ledger
```

**Stage 1**: Dense/sparse retrieval via Milvus
- Multi-vector queries
- Re-ranking
- Top-K filtering

**Stage 2**: Evidence blocks (if enabled)
- Citation-grade grounding
- Image attachment
- Bibliography tracking

**Outputs**:
```python
{
    "kb_context": "formatted context string",
    "evidence": {
        "ledger": {...},
        "bibliography": [...],
        "file_hits": [...]
    },
    "rag_ok": bool
}
```

**Dependencies**: Milvus, MongoDB, MinIO, Redis

---

### Maillon H — Templates SSOT

**Files**:
- `app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- `app/workflow_assets/templates/workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
- `app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`

**Structure**:
```json
{
  "nodes": [
    {"id": "n0", "type": "start", "data": {"name": "Start"}},
    {"id": "n1", "type": "vlm", "data": {...}},
    {"id": "n2", "type": "code", "data": {"code": "def main(inputs): ..."}},
    {"id": "n3", "type": "loop", "data": {"loopType": "condition", "condition": "..."}},
    {"id": "n4", "type": "condition", "data": {"conditions": {"0": "...", "1": "..."}}}
  ],
  "edges": [
    {"source": "n0", "target": "n1"},
    {"source": "n4", "sourceHandle": "condition-0", "target": "n5"}
  ],
  "global_variables": {...},
  "start_node": "n0"
}
```

**Node Types**:
| Type | Purpose |
|------|---------|
| `start` | Entry point |
| `vlm` | LLM inference |
| `code` | Python execution |
| `loop` | Iteration (condition/count) |
| `condition` | Branching |

**Edge Types**:
| sourceHandle | Meaning |
|-------------|---------|
| (empty) | Normal flow |
| `loop_body` | Enter loop |
| `loop_next` | Continue loop |
| `condition-N` | Branch N |

**Tests**: `test_workflow_templates_validate.py`

---

## Hard vs Soft Dependencies

### Hard Dependencies (Must Have)
| Dependency | Used By | Reason |
|------------|---------|--------|
| Redis | Engine, Checkpoints, Events | State persistence, SSE |
| CodeScanner | Sandbox | Security barrier |
| Graph validation | Engine | DAG integrity |

### Soft Dependencies (Can Be Stubbed)
| Dependency | Can Replace With | How |
|------------|-----------------|-----|
| Docker Sandbox | `HostCodeSandbox` | `LAYRA_CODE_SANDBOX=host` |
| Milvus | In-memory list | `rag_adapter.py` unit test |
| LLM API | Mock stream | ChatService test |
| MongoDB | In-memory | Repository layer |

---

## Test Coverage Matrix

| Maillon | Existing Tests | Missing Tests |
|---------|---------------|---------------|
| A. API | N/A (integration) | N/A |
| B. Graph | ✅ `test_workflow_engine_contract.py` | None |
| C. Engine | ✅ `test_workflow_engine_contract.py` | Headless offline execution |
| D. Sandbox | N/A | Local execution without Docker |
| E. Scanner | ✅ `test_workflow_engine_contract.py` | Extended pattern coverage |
| F. LLM | ✅ `test_chat_service_contract.py` | Streaming offline |
| G. RAG | N/A | In-memory retrieval |
| H. Templates | ✅ `test_workflow_templates_validate.py` | None |

---

## Policy: No Test Doubles

From `backend/tests/test_policy_no_test_doubles.py`:

**FORBIDDEN**:
- `mock`, `Mock`, `AsyncMock`, `MagicMock`
- `fake`, `Fake`, `faker`
- `dummy`, `Dummy`
- `unittest.mock`, `pytest_mock`

**ALLOWED**:
- Real implementations (integration-style)
- In-memory stubs via actual classes
- Fixtures that provision real services

---

## Notes

1. **TreeNode Singleton**: Must call `TreeNode._instances.clear()` between runs
2. **Redis Required**: Engine cannot run without Redis for checkpoints/events
3. **Docker Default**: Sandbox defaults to Docker; host mode is insecure
4. **Citation Gate**: RAG evidence validation only if `rag_citation_integrity_gate_enabled=True`
