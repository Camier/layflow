# Documentation Index (layflow)

Last updated: 2026-02-25

Purpose:
- Provide one quick index for operational docs in this folder.
- Keep generated/snapshot docs isolated under `docs/generated/`.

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

## Maintenance Rule

When adding or moving docs:
- Update `docs/TOOLING_DOCS_MAP.md` (canonical index) first.
- Update `docs/README.md` only when a new doc should be promoted into the short
  start-point list above.
