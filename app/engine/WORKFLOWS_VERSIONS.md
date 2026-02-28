# Workflows (Thesis Fork) - SSOT

Source-of-truth workflow assets live in:

- `app/workflow_assets/templates/` (workflow JSON templates)
- `app/workflow_assets/thesis_blueprint_minutieux/`
- `app/workflow_assets/thesis_blueprint_v3/`

Engine runtime code lives in:

- `app/engine/`

Legacy workflow exports were consolidated into archive bundles under
`artifacts/consolidated_archives/`.

---

## Canonical Templates (Keep These)

These are the templates operators should import/seed and run:

- `app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
  - Thesis Blueprint (Minutieux V2.1 FULL)
  - Topology: 33 nodes, 35 edges
- `app/workflow_assets/templates/workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
  - Thesis Blueprint + Eval Auto-Repair (Merged v1)
  - Topology: 42 nodes, 47 edges
- `app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`
  - Outline-generation focused academic workflow
  - Validated in CI gate

Security policy:

- Workflow JSON files must **never** contain a non-empty `api_key` / `apiKey`.
- Verify values are empty before committing exports.

---

## Legacy Snapshots (Archaeology Only)

Older workflow JSON exports were consolidated into archive bundles under:

- `artifacts/consolidated_archives/20260219/backend_workflows_legacy_json.tar.gz`
- `artifacts/consolidated_archives/20260219/backend_workflows_legacy_json.manifest.txt`

These legacy exports are not recommended for new runs.

Deprecated non-canonical templates were removed from `app/workflow_assets/templates/` on 2026-02-25
after validation failures and duplicate drift:
- `workflow_experimental.json` (invalid JSON)
- `workflow_v5_CONFIGURED_FIXED_REFINED.json` (invalid JSON duplicate)
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_FAST.json` (archived non-canonical FAST snapshot)

---

## Blueprint Authoring Assets

Reusable prompt/code-node sources used to (re)author templates:

- `app/workflow_assets/thesis_blueprint_minutieux/`
  - `prompts/` and `code_nodes/`
- `app/workflow_assets/thesis_blueprint_v3/`
  - `deploy_v3.py` plus `prompts/` and `code_nodes/`

These are CLI assets; they are not automatically executed by the UI workflow runner.

---

## Seeding Templates Into MongoDB (UI Visibility)

Workflows are listed in the UI from MongoDB (collection: `workflows`) under `settings.default_username`.

Import the canonical templates via the UI import flow or the workflow upsert API.
Default API prefix is `/api/v1` and the route is `POST /api/v1/workflow/workflows`.

```bash
PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py
```
