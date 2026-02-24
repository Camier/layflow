# Artifacts Directory Guide

Last updated: 2026-02-20

Purpose:
- Keep non-source outputs, audits, snapshots, and archives out of runtime code paths.
- Make it obvious which files are historical, disposable, or canonical references.

## Layout

- `artifacts/consolidated_archives/`
  - Dated tarballs and manifests created during cleanup passes.
- `artifacts/workflow_template_archives/`
- `artifacts/archived_adhoc_scripts/`
  - Ad-hoc test/debug scripts moved from repo root (2026-02-20 cleanup).
  - Archived workflow template snapshots moved out of SSOT template paths.

## Retention Rules

- Treat everything under `artifacts/` as non-canonical unless explicitly referenced by docs or code.
- Keep source-of-truth runtime assets in canonical locations:
  - `backend/app/workflows/templates/` for workflow templates
  - `scripts/` for operational entrypoints
  - `docs/` for active operator documentation
- Keep only actively referenced artifact families in this workspace.
- For new cleanup passes, create dated archive directories (`YYYYMMDD`) with a manifest.
- For transient reports not linked from active docs/code, delete after consolidation.

## Consolidation Notes

- Transient source backups moved out of runtime code paths are tracked in:
  - `artifacts/consolidated_archives/20260219/backend_workflow_backup_files.manifest.txt`
- Legacy workflow template backup snapshots were compacted into:
  - `artifacts/consolidated_archives/20260219/workflow_template_snapshots_legacy_20260213.manifest.txt`

## 2026-02-20 Cleanup Notes

- Removed `.env.new` (contained real secrets - security issue)
- Archived 18 ad-hoc scripts from root to `artifacts/archived_adhoc_scripts/`
- Removed backup files (`*.backup`, `*.bak`)
- Removed Windows artifact files (spaces in filenames)
- Cleaned cache directories (`.ruff_cache`, `__pycache__`)
- Updated `.gitignore` with additional patterns
