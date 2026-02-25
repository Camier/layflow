# Workflow Engine Module Guide

Last updated: 2026-02-25

Purpose:
- Provide a compact map of the execution engine internals.

## Key Files

- `backend/app/engine/workflow_engine.py`
  - Main orchestration loop and node dispatch.
- `backend/app/engine/graph.py`
  - Workflow graph and node topology handling.
- `backend/app/engine/sandbox.py`
  - Sandboxed code execution runtime.
- `backend/app/engine/mcp_tools.py`
  - MCP tool bridge and invocation wrappers.
- `backend/app/engine/code_scanner.py`
  - Static safety checks before sandbox execution.
- `backend/app/engine/components/checkpoint_manager.py`
  - Checkpoint save/resume state handling.

## Operational Notes

- Clear graph singleton state between runs when needed.
- Keep `experimental/` assets treated as mirrored/read-only.

## Related

- `backend/app/engine/AGENTS.md`
- `backend/app/engine/BLUEPRINT_ASSETS.md`
- `backend/app/engine/components/README.md`
