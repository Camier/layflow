# Architecture Boundary Proposals (Pass 2, No Code Changes)

Last updated: 2026-02-26
Status: Proposed (docs-only)

Purpose:
- Provide a clear, package-level consolidation plan without changing behavior yet.
- Reduce cross-module coupling and make future refactors safer.

Scope:
- No runtime code edits in this pass.
- No API contract changes in this pass.
- This document defines target boundaries and migration order only.

## 1) Current Friction Points

- Orchestration logic is split across API endpoints, chat services, and engine entrypoints.
- Retrieval concerns span multiple modules (`core/rag`, `retrieval`, `db/milvus`) with mixed contracts.
- External integrations (Milvus/model server/LiteLLM/optional Neo4j) are configured in multiple places.
- Generated mirror (`dist/`) can be mistaken for canonical source when boundaries are unclear.

## 2) Target Package Boundaries

### A. Orchestration Layer

Target package:
- `app/services/orchestration/`

Responsibility:
- Coordinate workflow/chat/eval execution from request to completion.
- Expose use-case-level services called by API endpoints.

Why:
- Keeps API endpoint files thin and focused on transport.
- Makes execution flows testable without HTTP wiring.

### B. Retrieval Contract Layer

Target packages:
- `app/retrieval/contracts/`
- `app/retrieval/adapters/`

Responsibility:
- `contracts/`: shared typed request/response objects for retrieval operations.
- `adapters/`: bridge to Milvus and provider-specific retrieval implementations.

Why:
- Makes retrieval behavior explicit and replaceable.
- Reduces implicit coupling between `core/rag`, `retrieval`, and `db`.

### C. Integration Adapter Layer

Target package:
- `app/integrations/`

Responsibility:
- Encapsulate external clients and provider-specific transport concerns.
- Keep retry/timeout/fallback behavior close to integration boundaries.

Why:
- Avoids scattering external-service behavior across runtime modules.
- Simplifies observability and failure handling patterns.

### D. Template Asset Governance Layer

Canonical stays:
- `app/workflow_assets/`

Proposed split inside `workflow_assets/`:
- `templates/` (runtime execution templates)
- `blueprints/` (authoring assets currently under `thesis_blueprint_*`)
- `prompts/` (prompt text assets by blueprint/version)

Why:
- Distinguishes execution artifacts from authoring material.
- Reduces confusion when promoting templates to runtime.

## 3) Migration Sequence (Future Code Work)

1. Create interfaces first:
- Add typed contracts and service interfaces in target packages.
- No behavior change; no endpoint changes.

2. Move orchestration calls behind services:
- Endpoint handlers call orchestration services.
- Keep existing response shapes.

3. Move retrieval path behind adapters:
- Funnel retrieval calls through `retrieval/contracts` + `retrieval/adapters`.
- Keep existing ranking and citation behavior.

4. Centralize external integrations:
- Move transport-level provider behavior to `integrations/`.
- Keep config keys and defaults unchanged.

5. Normalize workflow assets structure:
- Reorganize internal subfolders in `workflow_assets/` only after references are updated.

## 4) Non-Goals

- No rewrite of `workflow_engine.py`, `chat_service.py`, or `evidence_ledger.py` in one PR.
- No immediate package renames that break import paths across the codebase.
- No changing generated bundle layout under `dist/` in this phase.

## 5) Success Criteria

- Endpoints become transport-only with orchestration delegated to service layer.
- Retrieval call path is explicit from contract to adapter to store/provider.
- External integration behavior is centralized and observable.
- Team can answer "where do I edit X?" in one hop from `docs/ssot/stack.md`.

## 6) Related SSOT Docs

- `docs/ssot/stack.md`
- `OWNERSHIP.md`
- `docs/REPO_ORGANIZATION.md`
- `docs/REPO_CONSOLIDATION_PLAN.md`
