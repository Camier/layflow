# Workflow Template Archives

This directory stores non-canonical workflow template snapshots moved out of
`app/workflow_assets/templates/` during cleanup/consolidation passes.

Policy:
- Canonical runtime templates stay in `app/workflow_assets/templates/`.
- Timestamped backup/broken snapshots (`.bak_*`, `.broken_*`) should be consolidated
  into dated archives when they are no longer actively inspected.
- Treat archived files as forensic/history artifacts, not SSOT.

Current archive bucket:
- `artifacts/workflow_template_archives/20260219/`
- See `artifacts/workflow_template_archives/20260219/README.md`.
- `artifacts/workflow_template_archives/20260225/`
- See `artifacts/workflow_template_archives/20260225/README.md`.

Compacted legacy payloads:
- `artifacts/consolidated_archives/20260219/workflow_template_snapshots_legacy_20260213.manifest.txt`

Note:
- The legacy tar payload was pruned during artifact minimization; manifest provenance is retained.
