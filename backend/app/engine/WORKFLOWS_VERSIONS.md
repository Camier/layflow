# Workflows (Thesis Fork) - SSOT

This folder is the **single authoritative on-disk directory** for thesis workflow assets:

- JSON workflow templates (importable into the UI after seeding into MongoDB)
- Blueprint authoring assets (prompts + code nodes + helper scripts)

Engine implementation lives elsewhere:

- Workflow engine code: `backend/app/workflow/` (upstream-aligned)

Legacy workflow exports were consolidated into archive bundles under
`artifacts/consolidated_archives/`.

---

## Canonical Templates (Keep These)

These are the templates operators should import/seed and run:

- `templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
  - Thesis Blueprint (Minutieux V2.1 FULL)
  - Topology: 33 nodes, 35 edges
- `templates/workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
  - Thesis Blueprint + Eval Auto-Repair (Merged v1)
  - Topology: 42 nodes, 47 edges

Security policy:

- Workflow JSON files must **never** contain a non-empty `api_key` / `apiKey`.
- Verify values are empty before committing exports.

---

## Legacy Snapshots (Archaeology Only)

Older workflow JSON exports were consolidated into archive bundles under:

- `artifacts/consolidated_archives/20260219/backend_workflows_legacy_json.tar.gz`
- `artifacts/consolidated_archives/20260219/backend_workflows_legacy_json.manifest.txt`

These legacy exports are not recommended for new runs.

---

## Blueprint Authoring Assets

Reusable prompt/code-node sources used to (re)author templates:

- `thesis_blueprint_minutieux/`
  - `prompts/` and `code_nodes/`
- `thesis_blueprint_v3/`
  - `deploy_v3.py` plus `prompts/` and `code_nodes/`

These are CLI assets; they are not automatically executed by the UI workflow runner.

---

## Seeding Templates Into MongoDB (UI Visibility)

Workflows are listed in the UI from MongoDB (collection: `workflows`) under `settings.default_username`.

Import the canonical templates via the UI import flow or the workflow upsert API.
Default API prefix is `/api/v1` and the route is `POST /api/v1/workflow/workflows`.

```bash
cd backend
PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py
```
