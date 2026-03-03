> **Note**: This README is for human developers. For AI agent context, see [AGENTS.md](./AGENTS.md).


# Layflow Workspace

Last updated: 2026-02-26

Purpose:
- Define the canonical repository layout.
- Separate source-of-truth code/docs from generated and historical outputs.

## Architecture Quickstart

Start here when you need the authoritative architecture picture:
- `docs/ssot/stack.md`
  - Canonical architecture, runtime topology, ownership boundaries, and change routing.
- `OWNERSHIP.md`
  - Fast edit-boundary rules (what to edit vs what is generated/non-canonical).
- `docs/TOOLING_DOCS_MAP.md`
  - Operator-facing navigation for services, scripts, and workflow docs.

Fast orientation path:
1. Read `docs/ssot/stack.md`.
2. Confirm your edit target in `OWNERSHIP.md`.
3. Use `docs/TOOLING_DOCS_MAP.md` for run/validation commands.

## Canonical Source Paths

- `app/`
  - FastAPI application, workflow engine runtime, LLM services, retrieval.
  - Main entrypoint: `app/main.py`
- `tests/`
  - Test suite for the application.
- `services/`
  - Standalone services (rag_proxy, etc.)
- `tools/`
  - Backend Python tools and utilities.
- `scripts/`
  - Operator entrypoints for service start, validation, smoke gates, and bundle creation.
- `docs/`
  - Human-maintained operational and architecture documentation.

## Data and Runtime Paths (Not Source Code)

- `data/`
  - Runtime data, experiments, corpus files.
- `workflow_output/`
  - Generated run outputs; keep-list files are documented in `workflow_output/README.md`.
- `artifacts/`
  - Historical archives, manifests, and scratch outputs.
- `dist/`
  - Generated distribution bundle(s).
- `datalab_extraction/`
  - Large extracted corpora and assets.
- `model_weights/`
  - Local model weight/checkpoint storage.
- `model_server/`
  - Model serving infrastructure.

## Transitional / Legacy-Heavy Roots

- `reports/`
  - Historical analysis notes; non-canonical.
- `workflow_audit/`
  - Historical audit snapshots; non-canonical.

## Canonical Workflow Template Rule

- Canonical template directory:
  - `app/workflow_assets/templates/`

## Directory Structure (2026-02-26 Flattened)

```
layflow/
├── app/                    # Main FastAPI application
│   ├── main.py            # Entry point
│   ├── api/               # REST endpoints
│   ├── core/              # Config, LLM services
│   │   └── llm/           # ChatService + 6 extracted modules
│   ├── db/                # Database clients
│   ├── engine/            # Workflow runtime
│   │   └── components/    # 5 extracted handlers
│   ├── retrieval/         # RAG + evidence (4 modules)
│   ├── models/            # Pydantic models
│   └── workflow_assets/   # Templates (SSOT)
├── tests/                  # Test suite
├── services/               # Standalone services
│   └── rag_proxy/         # RAG proxy service
├── tools/                  # Backend tools
├── scripts/                # Operator scripts
├── docs/                   # Documentation
├── data/                   # Runtime data
└── workflow_output/        # Generated outputs
```

## Quick Validation Commands

```bash
./scripts/docs_status.sh --strict
PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py
PYTHONPATH=. python -c "from app.engine.workflow_engine import WorkflowEngine; print('OK')"
```
