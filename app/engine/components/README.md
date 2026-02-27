# Workflow Components Guide

Last updated: 2026-02-26

Purpose:
- Document reusable workflow-engine components extracted for better testability and separation of concerns.

## Files

### Core Infrastructure

- `constants.py` - Shared workflow execution constants and limits
  - `MAX_CONTEXT_SIZE`, `MAX_CONTEXT_ENTRIES`
  - `LOOP_LIMITS` (safety limits for condition/count loops)
  - `CHECKPOINT_CONFIG` (checkpoint triggers)

- `checkpoint_manager.py` - Workflow state checkpoints and resume coordination
  - `WorkflowCheckpointManager` class for save/restore/rollback

- `llm_client.py` - LLM call wrapper used by workflow engine paths
  - `LLMClient` class for OpenAI-compatible API calls

### State and Events (Phase 2C)

- `workflow_state.py` - Redis state persistence
  - `WorkflowStateManager` - save/load workflow execution state to Redis

- `redis_events.py` - Event publishing for workflow status
  - `RedisEventPublisher` - send pause events, update node status

### Execution Handlers (Phase 2C)

- `condition_handler.py` - Safe condition expression evaluation
  - `ConditionHandler` - safe_eval() for condition nodes with security sandboxing

- `loop_handler.py` - Loop node execution logic
  - `LoopHandler` - handle count/condition loop types

- `node_executor.py` - Individual node execution
  - `NodeExecutor` - execute code nodes (sandbox) and VLM nodes (LLM)
  - Runtime performance profile application
  - Scalar coercion for code node outputs

## Architecture

```
WorkflowEngine
├── WorkflowStateManager     (state persistence)
├── RedisEventPublisher      (event streaming)
├── ConditionHandler         (condition evaluation)
├── LoopHandler              (loop execution)
├── NodeExecutor             (node execution)
│   ├── CodeSandbox         (code nodes)
│   └── WorkflowLLMService  (VLM nodes)
└── WorkflowCheckpointManager (rollback support)
```

## Notes

- Components receive engine reference for access to shared state
- All handlers are designed to be testable in isolation
- Keep component changes aligned with `backend/app/engine/workflow_engine.py`
