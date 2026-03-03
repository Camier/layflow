# Documentation Index (layflow)

Last updated: 2026-03-03

Purpose:
- Provide one quick index for operational docs in this folder.
- Keep generated/snapshot docs isolated under `docs/generated/`.

## Primary Operator Flows

These are the canonical start points for common operational tasks:

### Service Startup
- `docs/INFRASTRUCTURE.md`
  - Redis, Milvus, Model Server, LiteLLM setup and endpoints.
  - Stack architecture SSOT: `docs/ssot/stack.md`

### Workflow Execution
- `docs/WORKFLOWS.md`
  - Headless workflow runtime, template governance, and execution commands.
  - Template SSOT: `app/workflow_assets/templates/`

### RAG Pipeline
- `docs/RAG_TESTING.md`
  - RAG evaluation, end-to-end testing, and evidence ledger.

### Testing
- `tests/test_workflow_templates_validate.py`
  - Run: `PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py`

### Quick Commands
- `docs/TOOLING_DOCS_MAP.md`
  - Complete command index for services, scripts, and validation.

## Start Points

- `docs/ssot/stack.md`
  - Canonical architecture and runtime stack source of truth.
- `docs/ARCHITECTURE_BOUNDARY_PROPOSALS.md`
  - No-code, package-boundary consolidation proposals for the next refactor pass.
- `OWNERSHIP.md`
  - Root-level SSOT ownership map (what to edit, what not to edit).
- `docs/TOOLING_DOCS_MAP.md`
  - Canonical navigation map for services, scripts, and workflow SSOT paths.
- `docs/REPO_ORGANIZATION.md`
  - Canonical vs generated directory boundaries.
- `docs/REPO_CONSOLIDATION_PLAN.md`
  - Step-by-step consolidation plan and prioritized maintainability changes.
- `docs/WORKFLOWS.md`
  - Workflow runtime lane, template governance, and execution-path notes.
- `docs/ENV_DIAG.md`
  - Environment diagnostics and runtime policy (`layflow-ml`, `PYTHONNOUSERSITE=1`).
- `docs/HEADLESS_BUNDLE_NODOCKER.md`
  - Headless bundle usage without Kafka/Docker.
- `docs/INFRASTRUCTURE.md`
  - Service endpoints, Milvus collections, LLM configuration.

## Maintenance Rule

When adding or moving docs:
- Update `docs/TOOLING_DOCS_MAP.md` (canonical index) first.
- Update `docs/README.md` only when a new doc should be promoted into the short
  start-point list above.
