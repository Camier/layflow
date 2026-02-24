# Workflow Engine

Autonomous multi-step orchestration engine with DAG traversal, Docker sandboxing, Redis checkpoints, and MCP tool integration.

## STRUCTURE

```
engine/
├── workflow_engine.py     # WorkflowEngine class — core orchestrator (~950 LOC)
├── graph.py               # TreeNode (singleton __new__) + WorkflowGraph
├── sandbox.py             # CodeSandbox — ephemeral Docker containers
├── code_scanner.py        # Static analysis of user code before execution
├── mcp_tools.py           # MCP (Model Context Protocol) tool invocation via SSE
├── rag_adapter.py         # RAG retrieval integration
├── llm_service.py        # LLM service wrapper
├── utils/
│   ├── utils.py          # Template replacement, brace matching
│   └── safe_parse.py    # Safe value parsing
├── components/
│   ├── checkpoint_manager.py  # Redis-backed state snapshots + rollback
│   ├── llm_client.py         # LLM call wrapper with circuit breakers
│   └── constants.py          # MAX_CONTEXT_SIZE, LOOP_LIMITS, CHECKPOINT_CONFIG
├── templates/            # Workflow JSON templates (SSOT)
│   ├── workflow_v5_CONFIGURED_FIXED_SANITIZED.json
│   ├── workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json
│   └── workflow_experimental.json
└── thesis_blueprint_v3/  # Thesis-specific code nodes
    ├── deploy_v3.py
    └── code_nodes/       # 11 Python code nodes
```

## WHERE TO LOOK

| Task | File | Notes |
|------|------|-------|
| Modify execution flow | `workflow_engine.py` | `_execute_node()` dispatches by `node_type` |
| Add node type | `workflow_engine.py` | Add case in `_execute_node()`, update `graph.py` validation |
| Change loop limits | `components/constants.py` | `LOOP_LIMITS` dict |
| Debug checkpoint failures | `components/checkpoint_manager.py` | Keys: `workflow:checkpoint:{task_id}` |
| Sandbox resource limits | `sandbox.py` | `SANDBOX_MEMORY_LIMIT` env var (default: 256m) |
| Add MCP tool server | `mcp_tools.py` | `mcp_call_tools()` connects via SSE URL |
| Workflow templates | `templates/*.json` | JSON workflow definitions (SSOT) |
| Thesis blueprint nodes | `thesis_blueprint_v3/code_nodes/` | Custom code nodes |

## NODE TYPES

| Type | Handler | Description |
|------|---------|-------------|
| `code` | `_execute_code_node()` | Python code in sandbox |
| `llm` | `_execute_llm_node()` | LLM prompt execution |
| `condition` | `_execute_condition_node()` | Branch logic |
| `input` | `_execute_input_node()` | User input gate |
| `loop` | `_execute_loop_node()` | Iteration control |

## WORKFLOW TEMPLATES

| Template | Purpose |
|----------|---------|
| `workflow_v5_CONFIGURED_FIXED_SANITIZED.json` | Latest stable workflow |
| `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json` | Thesis blueprint with eval |
| `workflow_experimental.json` | Experimental features |

## CONVENTIONS

- **TreeNode singleton**: `TreeNode.__new__` uses `_instances` dict. Same `node_id` → same object. **Must call `TreeNode._instances.clear()`** between workflow runs to avoid stale state.
- **Execution stack**: Nodes processed from `self.execution_stack`. Parents must succeed before children execute.
- **Condition nodes**: Evaluate safe Python expressions to select child branches.
- **Checkpoint triggers**: Automatic at gate nodes, loop completions, and configurable key nodes.
- **LLM calls**: All go through `LLMClient` with `@llm_service_circuit` circuit breaker.
- **Code scanning**: `CodeScanner` runs static analysis before Docker execution to block dangerous imports/operations.

## ANTI-PATTERNS

- Never modify `thesis_blueprint_v3/` code nodes directly — they are thesis assets.
- Never skip `CodeScanner` before sandbox execution.
- Never assume `TreeNode._instances` is clean — always clear between runs.
- Never commit API keys in workflow JSON exports (keys commonly named `api_key` / `apiKey`).

## EXECUTION FLOW

```
1. Load workflow JSON from template
2. Parse nodes/edges into WorkflowGraph
3. For each node in topological order:
   a. Check dependencies (parents must succeed)
   b. Execute node by type (code/llm/condition/input/loop)
   c. Store output in TreeNode context
   d. Trigger checkpoint if configured
4. Return final output
```
