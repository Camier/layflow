# Workflow Output Generation

## Overview

The headless workflow runner writes execution artifacts during runtime. `workflow_output/` is the default scratch area for these files.

This folder is not a source-of-truth code path. Templates remain under `backend/app/engine/templates/`.

## Typical Generated Layout

```
workflow_output/
├── <task_id>/global_variables.json
├── thesis_run_*/...
├── thesis-sceletium-outline-*/...
└── sceletium_refactor_run*/...
```

## Intentionally Versioned Reference Files

The repository keeps a minimal canonical sample bundle:
- `sceletium_thesis_data.json`
- `sceletium_thesis_full.md`
- `sceletium_thesis_outline.md`

Plus folder documentation:
- `README.md`
- `WORKFLOWS.md`

## Regeneration Command

```bash
micromamba run -n layflow-ml scripts/headless.sh run \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```

## Retention Rule

Generated run folders are treated as historical artifacts and are kept by default.
If an output needs a curated archive copy:
1. Copy it to `artifacts/consolidated_archives/<YYYYMMDD>/`.
2. Add a short manifest describing provenance.
3. Keep the original in `workflow_output/` unless explicit cleanup is requested.

---

**Last updated:** 2026-02-25
