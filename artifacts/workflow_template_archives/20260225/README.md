# Workflow Template Archives 20260225

Last updated: 2026-02-25

Purpose:
- Record archival/removal of non-canonical templates from
  `backend/app/engine/templates/` during consolidation.

Removed from runtime template directory:
- `workflow_experimental.json`
- `workflow_v5_CONFIGURED_FIXED_REFINED.json`
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_FAST.json`

Reason:
- Both files fail JSON parsing with an invalid control character at the same
  location and represented duplicate drift against canonical runtime templates.
- The FAST variant was an unreferenced, non-canonical speed snapshot replaced
  by the canonical SANITIZED template.

Usage rule:
- Do not restore these files into the runtime template directory.
- Use canonical templates documented in `backend/app/engine/templates/README.md`.
