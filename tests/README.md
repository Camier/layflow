# Backend Tests Guide

Last updated: 2026-02-26

Purpose:
- Explain what backend tests currently validate and how to run them.

## Current Coverage

Representative (non-exhaustive) test gates:

- `tests/test_workflow_templates_validate.py`
  - Validates the runtime-gated canonical template set (3 templates) can be parsed/validated.
- `tests/test_chat_service_contract.py`
  - Characterizes `ChatService` validation and parameter-normalization behavior.
- `tests/test_workflow_engine_contract.py`
  - Characterizes pure `WorkflowEngine` guardrails and validation behavior without mocks.
- `tests/test_policy_no_test_doubles.py`
  - Enforces strict ban on test-double patterns in `tests/*.py`.

## Run

```bash
pytest tests
pytest --collect-only -q tests
```

## Related

- `tools/run_workflow_headless.py` for validate-only command-line checks.
