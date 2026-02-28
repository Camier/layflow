# Layflow Workflow Contract

> **Generated**: 2026-02-21  
> **Purpose**: Define the contractual specifications for nodes, edges, and validation rules.

---

## 1. Node Types

### 1.1 Node Schema (Base)

All nodes follow this base schema:

```typescript
interface Node {
  id: string;           // Unique identifier (e.g., "n0", "node_start")
  type: NodeType;       // One of: "start", "vlm", "code", "loop", "condition"
  data: NodeData;       // Type-specific configuration
  position?: { x: number; y: number };  // UI positioning (optional)
}
```

### 1.2 Node Types

#### `start` — Entry Point

```typescript
interface StartNodeData {
  name: string;  // Display name, e.g., "Start"
}
```

**Constraints**:
- Exactly ONE `start` node per workflow
- Must be the `start_node` in workflow JSON
- No incoming edges allowed
- No `data` fields accessed by engine (minimal node)

**Example**:
```json
{"id": "n0", "type": "start", "data": {"name": "Start"}}
```

---

#### `vlm` — LLM/VLM Inference

```typescript
interface VLMNodeData {
  name: string;
  isChatflowInput?: boolean;        // Accepts user input
  isChatflowOutput?: boolean;        // Returns output to user
  useChatHistory?: boolean;          // Include chat context
  chatflowOutputVariable?: string;   // Variable name for output
  mcpUse?: MCPConfig;              // MCP tool configuration
  vlmInput?: string;                // Input template with {{vars}}
  prompt?: string;                  // Full system prompt
  modelConfig: ModelConfig;         // REQUIRED
}
```

**`modelConfig` Schema**:
```typescript
interface ModelConfig {
  model_id?: string;
  model_name: string;               // REQUIRED - e.g., "deepseek-chat"
  model_url: string;                // REQUIRED - e.g., "http://localhost:4000/v1"
  api_key?: string;
  base_used?: Array<{name: string; baseId: string}>;
  system_prompt?: string;
  temperature?: number;              // Default: 0.7
  max_length?: number;
  top_P?: number;
  top_K?: number;
  score_threshold?: number;
  force_non_stream?: boolean;
}
```

**Required Fields**: `model_name`, `model_url`

**Optional Fields**: All others have sensible defaults

**Example**:
```json
{
  "id": "n1",
  "type": "vlm",
  "data": {
    "name": "Generate Outline",
    "prompt": "You are a thesis assistant.",
    "vlmInput": "Write about {{thesis_topic}}",
    "modelConfig": {
      "model_name": "deepseek-chat",
      "model_url": "http://localhost:4000/v1",
      "temperature": 0.7
    }
  }
}
```

---

#### `code` — Python Code Execution

```typescript
interface CodeNodeData {
  name: string;
  code: string;                      // REQUIRED - Python function
}
```

**Code Contract**:
```python
def main(inputs: dict) -> None:
    """
    Args:
        inputs: Dict of global_variables at execution time
    Returns:
        None (print updates to stdout)
    """
    # Access variables via inputs.get('var_name')
    # Update via print protocol
    print("####Global variable updated####")
    print(f"variable_name = {json.dumps(value)}")
```

**Output Protocol**:
- Normal output: Printed to stdout
- Variable updates: Must print `####Global variable updated####` followed by `key = value` lines
- Values must be JSON-serializable

**Example**:
```json
{
  "id": "n2",
  "type": "code",
  "data": {
    "name": "Initialize Data",
    "code": "def main(inputs):\n    data = {'topic': inputs.get('thesis_topic')}\n    print('####Global variable updated####')\n    print(f'initial_data = {json.dumps(data)}')"
  }
}
```

---

#### `loop` — Loop Control

```typescript
interface LoopNodeData {
  name: string;
  loopType: "condition" | "count";  // REQUIRED
  maxCount?: number;                 // For "count" type
  condition?: string;                // For "condition" type - Python expression
}
```

**Loop Types**:

| Type | Behavior | Required Field |
|------|----------|----------------|
| `condition` | Iterate while expression is true | `condition` (Python expr) |
| `count` | Iterate `maxCount` times | `maxCount` (integer) |

**Loop Structure**:
```
loop_node
    │
    ├── loop_body → (single entry point into loop body)
    │
    └── loop_next → (single exit back to loop node)
```

**Constraints**:
- Exactly ONE `loop_body` edge (entry)
- Exactly ONE `loop_next` edge (exit)
- `loop_next` must point back to the loop node itself
- Safety limit: 1000 iterations for condition loops

**Example**:
```json
{
  "id": "n3",
  "type": "loop",
  "data": {
    "name": "Coverage Loop",
    "loopType": "condition",
    "condition": "loop_idx < axes_count"
  }
}
```

---

#### `condition` — Conditional Branching

```typescript
interface ConditionNodeData {
  name: string;
  conditions: Record<string, string>;  // REQUIRED - {"0": "expr", "1": "expr", ...}
}
```

**Constraints**:
- Must have at least one condition (usually 2: "0" and "1")
- Conditions evaluated via `safe_eval()` with `__builtins__={}`
- Each condition maps to a `sourceHandle`: `"condition-0"`, `"condition-1"`, etc.

**Example**:
```json
{
  "id": "n4",
  "type": "condition",
  "data": {
    "name": "Gate Check",
    "conditions": {
      "0": "gaps_found == True",
      "1": "gaps_found == False"
    }
  }
}
```

---

## 2. Edge Types

### 2.1 Edge Schema

```typescript
interface Edge {
  source: string;              // Source node ID
  target: string;             // Target node ID
  sourceHandle?: string;      // Optional handle for branching
  targetHandle?: string;      // Reserved (not used)
  id?: string;                // Optional edge ID
  type?: string;              // Edge type (default: "smoothstep")
}
```

### 2.2 Edge Types

| Type | `sourceHandle` | Description | Valid Source Node Types |
|------|---------------|-------------|----------------------|
| **Normal** | (empty/undefined) | Sequential flow | Any |
| **Loop Body** | `"loop_body"` | Enter loop iteration | `loop` |
| **Loop Next** | `"loop_next"` | Continue/exit loop | Any inside loop |
| **Condition N** | `"condition-N"` | Branch N (0, 1, 2...) | `condition` |

### 2.3 Edge Validation Rules

#### Normal Edge
```python
def _validate_normal_edge(source: TreeNode, target: TreeNode):
    # Cross-hierarchy check
    if target.loop_parent != source.loop_parent:
        raise ValueError(f"Cross-hierarchy connection: {source.name} -> {target.name}")
```

#### Loop Body Edge
```python
def _validate_loop_body_edge(loop_node: TreeNode, target: TreeNode):
    if loop_node.node_type != "loop":
        raise ValueError("loop_body edge used on non-loop node")
    if len(loop_node.loop_info) >= 1:
        raise ValueError("Loop node can only have one loop_body entry")
```

#### Loop Next Edge
```python
def _validate_loop_next_edge(source: TreeNode, loop_node: TreeNode):
    if source.loop_parent != loop_node:
        raise ValueError("loop_next edge does not point back to loop node")
    if len(loop_node.loop_next) >= 1:
        raise ValueError("Loop node can only have one loop_next exit")
```

#### Condition Edge
```python
def _validate_condition_edge(source: TreeNode, target: TreeNode, condition_idx: int):
    if source.node_type != "condition":
        raise ValueError("Condition edge used on non-condition node")
    # Same cross-hierarchy validation as normal
```

---

## 3. Graph Validation Rules

### 3.1 Reference Validation

```python
def _validate_references(nodes, edges, start_node):
    # 1. start_node must exist
    if start_node not in node_ids:
        raise ValueError(f"start_node '{start_node}' not found")
    
    # 2. All edge sources/targets must exist
    for edge in edges:
        if edge.source not in node_ids:
            raise ValueError(f"Edge source '{edge.source}' not found")
        if edge.target not in node_ids:
            raise ValueError(f"Edge target '{edge.target}' not found")
```

### 3.2 Hierarchy Validation

```python
def _validate_hierarchy(graph: WorkflowGraph):
    for node in graph._instances.values():
        for child in node.children:
            if child.loop_parent != node.loop_parent:
                raise ValueError(f"Hierarchy break: {node.name} -> {child.name}")
```

### 3.3 Cycle Detection

**Algorithm**: DFS with 3-color marking

```python
def _check_directed_cycles(graph: WorkflowGraph):
    visited = defaultdict(int)  # 0=unvisited, 1=visiting, 2=visited
    
    def dfs(node):
        if visited[node.node_id] == 1:  # Back edge = cycle
            raise ValueError(f"Cycle detected: {cycle_path}")
        if visited[node.node_id] == 2:
            return
        
        visited[node.node_id] = 1
        for child in node.children + node.loop_info + node.loop_next:
            dfs(child)
        visited[node.node_id] = 2
```

**Rule**: No directed cycles allowed. Use explicit `loop` nodes for iteration.

### 3.4 Loop Boundary Rules

| Rule | Constraint |
|------|------------|
| Single Entry | Loop node can have ONE `loop_body` edge |
| Single Exit | Loop node can have ONE `loop_next` edge |
| Exit Target | `loop_next` edge must point back to loop node |
| No Condition Exit | Loop exit cannot be a `condition` node |

---

## 4. Global Variables

### 4.1 Schema

```typescript
interface GlobalVariables {
  [key: string]: any;  // Any JSON-serializable value
}
```

### 4.2 Standard Variables (from templates)

| Variable | Type | Description |
|----------|------|-------------|
| `thesis_topic` | string | Thesis subject |
| `thesis_degree` | string | Academic degree |
| `thesis_format` | string | Format preference |
| `thesis_language` | string | Output language |
| `granularity_target` | string | Detail level |
| `target_length_pages` | number | Target page count |
| `loop_idx` | number | Current loop iteration |
| `gaps_found` | boolean | Gap detection flag |
| `needs_refinement` | boolean | Refinement needed flag |
| `pass_gate` | boolean | Gate pass flag |

### 4.3 Read/Write Patterns

**Read** (in code/condition nodes):
```python
# Via inputs dict
value = inputs.get("variable_name")

# Via global_variables in engine
self.global_variables.get("variable_name")
```

**Write** (code nodes):
```python
# Must print protocol
print("####Global variable updated####")
print(f"variable_name = {json.dumps(value)}")
```

---

## 5. Eventing/Checkpoints

### 5.1 Event Types (SSE)

```python
# Node events
{
    "event": "node",
    "node": {
        "id": "n1",
        "status": "running" | "pause" | True | False,
        "result": "...",
        "error": "...",
        "variables": {...},
        "create_time": "..."
    }
}

# Workflow events
{
    "event": "workflow",
    "workflow": {
        "status": "initializing" | "running" | "completed" | "failed" | "pause",
        "result": "...",
        "error": "..."
    }
}

# AI streaming
{
    "event": "ai_chunk",
    "ai_chunk": {
        "id": "n1",
        "result": "text chunk",
        "message_id": "..."
    }
}
```

### 5.2 Checkpoint Configuration

```python
CHECKPOINT_CONFIG = {
    "enabled": True,
    "on_loop_complete": True,      # After each iteration
    "on_condition_gate": True,     # After condition nodes
    "interval_nodes": 5,           # Every 5 nodes
    "max_checkpoints": 10,
}
```

### 5.3 Redis Keys

| Key Pattern | Content |
|-------------|---------|
| `workflow:{task_id}` | Task metadata (status, timestamps) |
| `workflow:{task_id}:nodes` | Node execution states |
| `workflow:{task_id}:events` | Event stream |
| `workflow:{task_id}:checkpoint:{id}` | Checkpoint snapshots |
| `workflow:{task_id}:state` | Full state for resume |

---

## 6. Execution Semantics

### 6.1 Node Execution Order

1. **Pre-execution**: Check cancellation, skip already-executed
2. **Breakpoint handling**: Pause if node in breakpoints
3. **Execute node**: Dispatch by `node_type`
4. **Post-execution**: Save checkpoint, emit events

### 6.2 Expression Evaluation (`safe_eval`)

```python
def safe_eval(expr: str, global_variables: dict) -> any:
    """
    Secure evaluation of Python expressions.
    
    Args:
        expr: Python expression (no statements)
        global_variables: Available variables
    
    Returns:
        Evaluated result
    
    Raises:
        ValueError: If expression unsafe or syntax error
    """
    # White-listed builtins only
    # No access to modules, files, network
    return eval(expr, {"__builtins__": {}}, global_variables)
```

### 6.3 Value Coercion

The engine automatically coerces string values:

| Input | Coerced To |
|-------|------------|
| `"true"` / `"True"` | `True` |
| `"false"` / `"False"` | `False` |
| `"null"` / `"None"` | `None` |
| `"123"` (numeric string) | `123` |
| `"123.45"` (float string) | `123.45` |
| Other | String (stripped) |

---

## 7. Error Handling

### 7.1 Error Types

| Error | Cause | Recovery |
|-------|-------|----------|
| `ValueError` | Validation failure | Fail fast |
| `GraphError` | Cycle/invalid structure | Fail fast |
| `SandboxError` | Code execution failure | Checkpoint rollback |
| `LMError` | LLM API failure | Retry → circuit break |
| `RAGError` | Retrieval failure | Skip RAG, continue |

### 7.2 Rollback Strategy

```python
try:
    result = await execute_node(node)
except Exception as e:
    rollback_success = await checkpoint_manager.rollback_to_checkpoint()
    if rollback_success:
        raise ValueError(f"Node {node.node_id} failed, rolled back: {e}")
    else:
        raise  # No checkpoint available
```

---

## 8. Summary Cheat Sheet

| Node Type | Required Fields | Special Handle |
|-----------|-----------------|----------------|
| `start` | `name` | — |
| `vlm` | `name`, `modelConfig` (model_name, model_url) | — |
| `code` | `name`, `code` | — |
| `loop` | `name`, `loopType` + (`condition` or `maxCount`) | `loop_body`, `loop_next` |
| `condition` | `name`, `conditions` | `condition-0`, `condition-1`, ... |

| Edge Type | sourceHandle | Valid From |
|-----------|--------------|------------|
| Normal | (none) | Any node |
| Loop Body | `loop_body` | `loop` node |
| Loop Next | `loop_next` | Any node in loop |
| Condition | `condition-N` | `condition` node |
