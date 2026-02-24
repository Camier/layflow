# Workflow Engine Module Guide

Last updated: 2026-02-19

Purpose:
- Provide a compact map of the execution engine internals.

## Key Files

- `backend/app/workflow/workflow_engine.py`
  - Main orchestration loop and node dispatch.
- `backend/app/workflow/graph.py`
  - Workflow graph and node topology handling.
- `backend/app/workflow/sandbox.py`
  - Sandboxed code execution runtime.
- `backend/app/workflow/mcp_tools.py`
  - MCP tool bridge and invocation wrappers.
- `backend/app/workflow/code_scanner.py`
  - Static safety checks before sandbox execution.
- `backend/app/workflow/components/checkpoint_manager.py`
  - Checkpoint save/resume state handling.

## Operational Notes

- Clear graph singleton state between runs when needed.
- Keep `experimental/` assets treated as mirrored/read-only.

## Related

- `backend/app/workflow/AGENTS.md`
- `backend/app/workflow/components/README.md`
