# Backend Tests Guide

Last updated: 2026-02-19

Purpose:
- Explain what backend tests currently validate and how to run them.

## Current Coverage

- `backend/tests/test_workflow_templates_validate.py`
  - Validates canonical workflow templates can be parsed/validated.
- `backend/tests/test_chat_service_contract.py`
  - Characterizes `ChatService` validation and parameter-normalization behavior.
- `backend/tests/test_workflow_engine_contract.py`
  - Characterizes pure `WorkflowEngine` guardrails and validation behavior without mocks.
- `backend/tests/test_policy_no_test_doubles.py`
  - Enforces strict ban on test-double patterns in `backend/tests/*.py`.

## Run

```bash
pytest backend/tests
```

## Related

- `backend/scripts/run_workflow_headless.py` for validate-only command-line checks.
