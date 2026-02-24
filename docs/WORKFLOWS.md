# Workflow Engine Documentation

## Overview

The Layflow thesis workspace includes an autonomous multi-step orchestration engine that executes research workflows as directed acyclic graphs (DAGs). Workflows combine LLM prompting, Python code execution in Docker sandboxes, and RAG-based evidence retrieval.

## Architecture

```
workflow_engine.py (orchestrator)
├── DAG Traversal (graph.py)
├── Node executors
│   ├── code → CodeSandbox (sandbox.py + code_scanner.py)
│   ├── llm → LLMService (llm_service.py + rag_adapter.py)
│   ├── condition → Branch selection
│   ├── input → User input gate
│   └─ loop → Iteration control
├── Checkpoints (Redis-backed, checkpoint_manager.py)
└── MCP Tools (mcp_tools.py)
```

## Node Types

| Type | Handler | Description | Use Case |
|------|---------|-------------|----------|
| `start` | `_execute_start_node()` | workflow entry point | No-op placeholder |
| `code` | `_execute_code_node()` | Python code in sandbox | Data parsing, file I/O, transformations |
| `llm` | `_execute_llm_node()` | LLM prompt execution | Requirements, outlining, analysis |
| `vlm` | `_execute_vlm_node()` | Vision LLM with RAG | Image analysis with document context |
| `condition` | `_execute_condition_node()` | Branch logic | Conditional execution paths |
| `input` | `_execute_input_node()` | User input gate | Pause for manual input |
| `loop` | `_execute_loop_node()` | Iteration control | Repeat until condition met |

## Workflow Templates

Location: `backend/app/engine/templates/`

### Certified Templates (SSOT)

| Template | Purpose | Validation |
|----------|---------|------------|
| `workflow_v5_CONFIGURED_FIXED_SANITIZED.json` | Latest stable workflow | ✅ Validated |
| `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json` | Thesis blueprint with eval | ✅ Validated |
| `workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json` | Academic generic with coherence & humanized titles | ✅ Validated |

### Research-Specific Templates

| Template | Purpose |
|----------|---------|
| `thesis_sceletium_micro_outline.json` | Detailed chapter/section outline (763 lines) |
| `thesis_sceletium_topics.json` | Research topics, seed axes, thread lines (279 lines) |
| `workflow_experimental.json` | Experimental features (not in CI) |

## Commands

### Validate Workflow

```bash
# Via micromamba
micromamba run -n layflow-ml scripts/headless.sh validate --workflow <path>

# Via headless script
scripts/headless.sh validate --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```

### Run Workflow

```bash
# Full workflow execution (requires Redis)
micromamba run -n layflow-ml scripts/headless.sh run \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json \
  --set thesis_topic="Ethnopharmacology of Sceletium tortuosum" \
  --set thesis_degree="PhD" \
  --set thesis_format="standard" \
  --set thesis_language="fr" \
  --set discipline_hint="social_sciences"
```

### Resume Workflow

```bash
# Resume from checkpoint for debugging
micromamba run -n layflow-ml scripts/headless.sh resume-debug \
  --workflow <path> --task-id <task_id>

# Resume and wait for user input
micromamba run -n layflow-ml scripts/headless.sh resume-input \
  --workflow <path> --task-id <task_id>
```

### Inspect Data Sources

```bash
# Quick inspection of extracted corpora
micromamba run -n layflow-ml scripts/headless.sh inspect --sample
micromamba run -n layflow-ml scripts/headless.sh inspect --json
```

## Validation Gate

The release smoke includes workflow validation:

```bash
# Full release gate (workflow validation + pytest + runtime probe)
./scripts/release_smoke.sh --with-runtime
```

## Conventions

### TreeNode Singleton Pattern

```python
# Same node_id → same object (singleton)
TreeNode(node_id="n1") is TreeNode(node_id="n1")  # True

# MUST clear between runs!
TreeNode._instances.clear()
```

### Code Node Safety

All Python code in `code` nodes runs through `CodeScanner`:
- Blocks dangerous imports (`os.system`, `subprocess`, etc.)
- Prevents `eval()` usage
- Enforces restricted builtins

### Checkpoint Format

Checkpoints stored in Redis with pattern:
```
workflow:checkpoint:{task_id}
```

Contains:
- Node outputs
- Execution state
- Rollback metadata

### RAG Integration

LLM nodes with `base_used` configuration enable RAG:

```json
{
  "base_used": [
    {
      "name": "Thesis Corpus",
      "baseId": "colpali_kanna_128"
    }
  ]
}
```

## Anti-Patterns

| Anti-Pattern | Consequence | Fix |
|--------------|-------------|-----|
| Modifying `thesis_blueprint_v3/` directly | Breaks thesis continuity | Update `experimental/` instead |
| Skipping `CodeScanner` | Security risk | Always validate before execution |
| Not clearing `TreeNode._instances` | Stale state across runs | Add `clear()` between runs |
| Committing API keys in JSON | Security risk | Remove keys, use env vars |
| Modifying workflow_output artifacts | Lost on re-run | Regenerate from templates |

## Execution Flow

```
1. Load workflow JSON from templates/
2. Parse nodes/edges into WorkflowGraph
3. For each node in topological order:
   ├─ Check dependencies (parents must succeed)
   ├─ Execute node by type:
   │  ├─ code → sandbox + code_scanner
   │  ├─ llm → rag_adapter + llm_service
   │  ├─ condition → safe_eval
   │  ├─ input → user input
   │  └─ loop → iterate until condition
   ├─ Store output in TreeNode.context
   └─ Trigger checkpoint if configured
4. Return final output to workflow_output/
```

## Troubleshooting

### "Redis not reachable"

```bash
# Start Redis manually
redis-server --port 6379 --daemonize yes

# Or let headless.sh auto-start it
scripts/headless.sh run ...
```

### Template validation fails

```bash
# Check JSON syntax
python -c "import json; json.load(open('<path>'))"

# Validate structure
python -c "
from app.engine.workflow_engine import WorkflowEngine
from pathlib import Path
wf = WorkflowEngine.load_template(Path('<path>'))
print('Valid:', wf.workflow_id)
"
```

### Node execution hangs

```bash
# Check Docker connectivity
docker ps

# Check Redis connectivity
redis-cli ping
```

## Workflow Template Structure

### Minimal Template

```json
{
  "workflow_id": "unique-id",
  "workflow_name": "My Workflow",
  "nodes": [
    {
      "id": "n0",
      "type": "start",
      "data": {"name": "Start"}
    },
    {
      "id": "n1",
      "type": "llm",
      "data": {
        "name": "Analysis",
        "prompt": "Analyze: {{input}}",
        "modelConfig": {"model_id": "thesis_deepseek_reasoner"}
      }
    }
  ],
  "edges": [
    {"from": "n0", "to": "n1"}
  ]
}
```

### Research Template (Sceletium)

```json
{
  "research_area": "Ethnopharmacology",
  "provisional_research_question": "How to study Sceletium through an ethno-psycho-pharmacological lens...",
  "thesis_type": "interdisciplinary",
  "seed_axes": [
    {
      "axis_id": "AX1",
      "label": "Traditional Uses",
      "suggested_queries": ["Sceletium traditional use Khoi San"]
    }
  ],
  "structure_preferences": {
    "chapters": [
      {"id": "C1", "title": "Introduction"}
    ]
  }
}
```

## Performance Benchmarks

| Operation | Latency (typical) |
|-----------|-------------------|
| Node execution (code) | 1-3s |
| Node execution (llm) | 3-10s |
| RAG retrieval | 1-2s |
| Checkpoint save | <100ms |

## Integration Points

| Service | Component | Connection |
|---------|-----------|------------|
| Model Server | `llm_service.py` | `MODEL_SERVER_URL` |
| Milvus | `rag_adapter.py` | `MILVUS_URI` |
| Redis | `checkpoint_manager.py` | `REDIS_DSN` |
| Docker | `sandbox.py` | `DOCKER_HOST` |

---

**Last updated:** 2026-02-22  
**Template count:** 6 (4 validated, 2 experimental)  
**Test status:** 20/20 passing ✅
