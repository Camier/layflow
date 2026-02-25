# Repo Consolidation Plan (No Architecture Changes)

Last updated: 2026-02-25
Scope: repository declutter and structural clarity only (no runtime redesign).

## Goals

- Keep only used and meaningful code paths obvious to contributors.
- Remove or quarantine cruft/legacy fragments from canonical source paths.
- Make ownership boundaries unambiguous across source, generated outputs, and archives.
- Preserve historical execution outputs unless explicit cleanup is requested.

## Non-Goals

- No workflow graph redesign.
- No API contract redesign.
- No service topology or deployment model changes.

## Confirmed Clutter/Redundancy Signals

1. Backend is source + large data payload mixed in one tree.
- Evidence: `backend/` is ~367M, while `backend/app/` is ~2.2M and `backend/data/` is ~364M.
- Impact: source navigation is noisy; code vs dataset boundaries are less obvious.

2. Two `data` roots coexist (`backend/data/` and repo-root `data/`).
- Evidence: `backend/data/` (~364M) and `data/` (~61M, mostly logs).
- Impact: unclear runtime write target for logs and operators.

3. Generated mirror tree duplicates backend layout.
- Evidence: `dist/layflow-headless/backend/...` mirrors canonical files under `backend/...`.
- Impact: accidental edits in generated tree remain a recurring risk.

4. Tracked local-tool state exists under backend.
- Evidence: `backend/.claude-dev-helper/open-files.json`, `backend/.plugin-config/claude-dev-helper.json` are tracked.
- Impact: repository noise and environment-specific drift.

5. Documentation path drift existed in structural docs (baseline; resolved in PR 1).
- Baseline evidence:
  - `backend/app/README.md` referenced `backend/app/utils/` which does not exist.
  - `OWNERSHIP.md` referenced `workflow_output/AGENTS.md`, `format_thesis_output.py`, `apply_fixes.py` that are not present.
- Impact: misleading navigation and onboarding friction.

6. Naming pattern inconsistency in docs.
- Evidence: mixed `docs/*.md` and `docs/*.d` in active docs surface.
- Impact: weak discoverability and unclear canonical-vs-generated doc semantics.

## Proposed Structure (Transparent and Minimal)

```text
./
├── backend/                    # Canonical runtime/backend source + backend-local data
│   ├── app/                    # FastAPI + engine + retrieval + schemas
│   ├── rag_proxy/              # Companion service
│   ├── scripts/                # Backend-internal python runners
│   ├── tests/                  # Backend tests
│   └── data/                   # Backend-facing corpora/metadata/experiments (documented)
├── scripts/                    # Operator entrypoints (shell + utility scripts)
│   └── lib/                    # Shared shell helpers (env/redis/paths)
├── docs/                       # Canonical operational and structural docs
│   ├── generated/              # Optional: generated doc artifacts (from .d migration)
│   └── *.md
├── workflow_output/            # Generated run outputs; tiny intentional keep-list only
├── artifacts/                  # Archives, diagnostics, historical bundles
├── dist/                       # Generated distribution mirrors; never canonical
├── datalab_extraction/         # Large extracted corpus assets
└── model_weights/              # Local model assets
```

## Prioritized PR-Sized Migration Steps

### PR 1 (P0): Structural Docs Truth Pass

Goal: remove navigation drift first, without touching runtime behavior.

Changes:
- Fix invalid path references in:
  - `backend/app/README.md`
  - `OWNERSHIP.md`
  - any docs that still point to removed paths.
- Add one explicit "canonical vs generated" table in `docs/REPO_ORGANIZATION.md`.

Validation:
- `./scripts/docs_status.sh --strict`
- `rg -n "backend/app/utils|workflow_output/AGENTS.md|format_thesis_output.py|apply_fixes.py" backend/app/README.md backend/app/common/README.md backend/app/common/AGENTS.md OWNERSHIP.md docs/README_WORKFLOW_EXTRACTION_LAYRA.md`

Rollback:
- Revert docs-only commit.

### PR 2 (P0): Remove Tracked Local Tool State

Goal: keep repository source-only, remove machine-local editor/helper state.

Changes:
- Remove tracked files:
  - `backend/.claude-dev-helper/open-files.json`
  - `backend/.plugin-config/claude-dev-helper.json`
- Keep ignore rules as-is (`.claude-dev-helper/`, `.plugin-config/`).

Validation:
- `git ls-files | rg "claude-dev-helper|plugin-config"` returns none.

Rollback:
- Restore files from git history if needed (unlikely).

### PR 3 (P1): Data Root Clarification (No Behavior Change)

Goal: make data/log ownership explicit without changing architecture.

Status (2026-02-25):
- Completed: default log path now resolves to absolute backend-local path
  (`backend/data/logs/app.log`) via config discovery helper.
- Completed: historical repo-root `data/logs/` spillover moved to
  `artifacts/consolidated_archives/20260225/root_data_logs/`.
- Completed: root `data/logs/` now explicitly ignored to prevent re-tracking.

Changes:
- Document runtime write policy for logs and data in:
  - `backend/data/README.md`
  - `docs/REPO_ORGANIZATION.md`
- Decide and enforce one canonical log root (recommended: `backend/data/logs/`), then align config/docs.
- If keeping repo-root `data/` temporarily, mark it transitional in docs.

Validation:
- Start backend and verify logs land in the documented canonical path.
- `rg -n "log_file|backend/data/logs|data/logs" backend/app/core/config docs`

Rollback:
- Revert config-path change (if any) and doc references.

### PR 4 (P1): Docs Naming/Placement Hygiene

Goal: unify naming patterns and separate generated docs from authored docs.

Status (2026-02-25):
- Completed: migrated active `docs/*.d` files into `docs/generated/*.md`.
- Completed: `scripts/docs_status.sh` target list updated to new generated-doc paths.

Changes:
- Migrate active `docs/*.d` files to either:
  - `docs/generated/*.md` (if generated), or
  - `docs/*.md` (if hand-maintained).
- Update `scripts/docs_status.sh` target list accordingly.

Validation:
- `./scripts/docs_status.sh --strict`
- `find docs -maxdepth 2 -type f | sort`

Rollback:
- Keep compatibility symlinks or revert rename commit.

### PR 5 (P1): Script Surface Consolidation

Goal: reduce low-risk duplication in operator shell scripts.

Status (2026-02-25):
- Completed: centralized canonical workflow template path constants in `scripts/lib/workflows.sh`.
- Completed: wrappers now source shared workflow constants instead of hardcoding duplicate paths.

Changes:
- Centralize repeated canonical workflow path constants in `scripts/lib/`.
- Keep wrappers (`headless.sh`, `workflow_ctl.sh`, `release_smoke.sh`) but reduce copy-pasted defaults.

Validation:
- `shellcheck scripts/*.sh scripts/lib/*.sh` (if available)
- `./scripts/release_smoke.sh` (without `--with-runtime`)

Rollback:
- Revert helper import changes and restore inline constants.

### PR 6 (P2): Archive and Generated Boundaries Hardening

Goal: make accidental source pollution harder.

Status (2026-02-25):
- Completed (guardrails): added suspicious backup/temp file detection in `scripts/project_status.sh` for canonical source paths.
- Remaining (optional): extend guardrails with additional project-specific patterns if new clutter classes appear.

Changes:
- Confirm `dist/` and `workflow_output/` are treated as generated in docs and `.gitignore`.
- Add brief guardrails in `scripts/project_status.sh` to flag suspicious files in canonical source paths (backups, temp files).
- Keep existing historical runs in `workflow_output/`; archive by copy (not move/delete) when curating.

Validation:
- `./scripts/project_status.sh`
- `git status --short`

Rollback:
- Revert guardrail additions only.

## Recommended Execution Order

1. PR 1 (docs truth)
2. PR 2 (tracked local state removal)
3. PR 3 (data root clarity)
4. PR 4 (docs naming)
5. PR 5 (script duplication cleanup)
6. PR 6 (guardrails)

## Definition Of Done

- Structural docs point only to existing canonical paths.
- No tracked local-editor/helper state remains.
- Data/log root ownership is explicit and verified.
- Generated/archive trees are clearly non-canonical and hard to mistake for source.
- Script defaults are centralized where low-risk and tested.
- Historical run/audit outputs are preserved.
