# Repo Consolidation Plan

Last updated: 2026-02-26
Scope: consolidate used/meaningful code paths, remove low-value cruft, and make directory/dependency structure explicit.

## Objectives

- Keep one obvious canonical path per concern.
- Keep historical outputs and archives intact unless explicitly requested otherwise.
- Prefer low-risk, PR-sized moves over broad rewrites.

## Proposed Structure (Target - Flattened)

```text
./
├── app/                           # Main FastAPI application
│   ├── engine/                    # Runtime engine code only
│   ├── workflow_assets/           # Templates + blueprint authoring assets (SSOT)
│   ├── api/                       # REST endpoints
│   ├── core/                      # Config, LLM, RAG services
│   ├── db/                        # Database repositories
│   ├── retrieval/                 # Evidence ledger, embeddings
│   ├── models/                    # Domain models
│   ├── schemas/                   # API schemas
│   ├── common/                    # Task queue, middleware
│   ├── eval/                      # Evaluation utilities
│   └── framework/                 # Framework helpers
├── services/                      # Standalone services
│   └── rag_proxy/                 # RAG proxy FastAPI service
├── tools/                         # Backend Python workflow utilities
├── tests/                         # Test suite
├── data/                          # Runtime data (corpus, logs, experiments)
├── scripts/                       # Operator scripts
│   └── lib/                       # Shared shell helpers
├── docs/                          # Documentation
│   ├── generated/                 # Generated/snapshot docs only
│   └── *.md                       # Authored operational docs
├── workflow_output/               # Generated runs (preserved)
├── artifacts/                     # Archives and historical diagnostics (preserved)
├── dist/                          # Generated bundle mirror (never canonical)
└── datalab_extraction/            # Corpus assets (not application source)
```

## Priority Change List

### P0: Flattened Structure (completed)

- Moved `backend/app/` to `app/`
- Moved `backend/tests/` to `tests/`
- Moved `backend/data/` to `data/`
- Moved `backend/rag_proxy/` to `services/rag_proxy/`
- Moved `backend/tools/` to `tools/`
- Config files moved to root: `requirements.txt`, `pytest.ini`
- Removed `backend/` directory

### P0: Canonical Python Tooling Surface (completed)

- `tools/` contains canonical tool entrypoints.
- Shell wrappers call `tools/*` directly.

### P0: Structural Docs and Guardrail Alignment (in progress)

- Update AGENTS/README/docs references to reflect:
  - runtime engine in `app/engine/`
  - assets SSOT in `app/workflow_assets/`
  - canonical Python tools in `tools/`
- Update `scripts/docs_status.sh` targets/rules to match the new structure.

### P1: Compatibility Cleanup Window (minimal policy)

- Remove compatibility links/wrappers after reference scans are clean across docs, scripts, tests, and bundle packaging.

### P1: Source/Generated Boundary Hardening (next)

- Keep `docs/generated/`, `dist/`, `workflow_output/`, `artifacts/` clearly marked non-canonical.
- Ensure no build/runtime instructions point to generated mirrors as source.

### P2: Low-Risk Duplication Reduction (next)

- Consolidate repeated path constants and operational defaults into `scripts/lib/*`.
- Keep behavior identical; avoid runtime logic changes.

### P3: Boundary Clarification Refactor (planned, no behavior change)

- Define package-level seams before any runtime refactor:
  - workflow orchestration services
  - retrieval contract/adapters
  - provider/integration adapters
- Keep this as a docs-first pass before code movement.
- Canonical proposal doc: `docs/ARCHITECTURE_BOUNDARY_PROPOSALS.md`

## Validation Gates

- `bash -n scripts/*.sh scripts/lib/*.sh`
- `./scripts/docs_status.sh --strict`
- `micromamba run -n layflow-ml scripts/headless.sh validate --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`
- `PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py`

## Explicit Preservation Policy

- Keep old outputs under `workflow_output/` and `artifacts/`.
- Do not delete archives/history as part of structural cleanup.
- Prefer archive-by-copy for any future output curation.
