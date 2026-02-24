# Consolidated Archives (2026-02-19)

This directory contains dated archive bundles created during cleanup passes.

## Contents

- `backend_workflows_legacy_json.tar.gz`
- `backend_workflows_legacy_json.manifest.txt`
- `backend_workflows_pointer_tree.manifest.txt`
- `backend_workflow_backup_files.manifest.txt`
- `workflow_output_generated.manifest.txt`
- `ingest_validation_runs_legacy.manifest.txt`
- `smoke_ledgers_legacy.manifest.txt`
- `workflow_template_snapshots_legacy_20260213.manifest.txt`

## Keep Live vs Archived

- Keep live:
  - `artifacts/ingest_validation_runs/20260215_110311`
  - `artifacts/smoke_ledgers/20260215_213713_one_for_each`
- Older runs were archived here to reduce directory noise.

## Usage

- Treat retained tarballs as historical snapshots.
- Use matching `*.manifest.txt` files to map archived paths back to original locations.
- Some non-referenced tar payloads were pruned during artifact minimization; their
  path mappings remain in the corresponding manifest files.
