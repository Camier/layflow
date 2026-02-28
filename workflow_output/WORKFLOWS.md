# Workflow Output Generation

## Overview

The headless workflow runner writes execution artifacts during runtime. `workflow_output/` is the default output area.

This folder is not a source-of-truth code path. Templates remain under `app/workflow_assets/templates/`.

## Typical Generated Layout

```
workflow_output/
├── <task_id>/global_variables.json
├── thesis_run_*/...
├── thesis-sceletium-outline-*/...
└── sceletium_refactor_run*/...
```

## Reference Files And Retention

- Tracked keep-list and retention policy are defined in:
  - `workflow_output/README.md`
- Keep `WORKFLOWS.md` focused on generation usage and template pointers.

## Regeneration Command

```bash
micromamba run -n layflow-ml scripts/headless.sh run \
  --workflow app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```

---

**Last updated:** 2026-02-26
