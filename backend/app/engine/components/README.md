# Workflow Components Guide

Last updated: 2026-02-19

Purpose:
- Document reusable workflow-engine components.

## Files

- `backend/app/workflow/components/checkpoint_manager.py`
  - Workflow state checkpoints and resume coordination.
- `backend/app/workflow/components/constants.py`
  - Shared workflow execution constants and limits.
- `backend/app/workflow/components/llm_client.py`
  - LLM call wrapper used by workflow engine paths.

## Notes

- Keep component changes aligned with `backend/app/workflow/workflow_engine.py`.
