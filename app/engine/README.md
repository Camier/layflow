# Workflow Engine Module Guide

Last updated: 2026-02-26

Purpose:
- Provide a compact map of the execution engine internals.

## Key Files

- `app/engine/workflow_engine.py`
  - Main orchestration loop and node dispatch.
- `app/engine/graph.py`
  - Workflow graph and node topology handling.
- `app/engine/sandbox.py`
  - Sandboxed code execution runtime.
- `app/engine/mcp_tools.py`
  - MCP tool bridge and invocation wrappers.
- `app/engine/code_scanner.py`
  - Static safety checks before sandbox execution.
- `app/engine/components/checkpoint_manager.py`
  - Checkpoint save/resume state handling.

## Operational Notes

- Clear graph singleton state between runs when needed.
- Keep `experimental/` assets treated as mirrored/read-only.

## Related

- `app/engine/AGENTS.md`
- `app/engine/BLUEPRINT_ASSETS.md`
- `app/engine/components/README.md`
