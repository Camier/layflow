# Workflow Engine Documentation

Last updated: 2026-02-26

## Overview

Layflow workflows are DAG-based runtime templates executed by the workflow engine.
The canonical runtime lane is:

- `scripts/headless.sh`
- `tools/run_workflow_headless.py`
- `app/engine/workflow_engine.py`

The engine executes workflow nodes (`code`, `llm`, `vlm`, `condition`, `input`, `loop`) with Redis-backed state/checkpoints and optional Milvus-backed retrieval.

## Runtime Architecture

```text
headless.sh
  -> run_workflow_headless.py
    -> WorkflowEngine (workflow_engine.py)
      -> node executors
        - code: sandbox.py + code_scanner.py
        - llm/vlm: llm_service.py (+ chat_service/provider registry for retrieval)
        - condition: safe_eval branch selection
        - input: user gate
        - loop: iteration control
      -> checkpoint_manager.py (Redis)
```

## Runtime-Gated Canonical Templates

Location: `app/workflow_assets/templates/`

- `workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- `workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json`
- `workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`

These are the templates covered by `tests/test_workflow_templates_validate.py` (3-file gate).
For full directory inventory and governance, see `app/workflow_assets/templates/README.md`.

## Outline Workflow Notes

Template:
- `workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json`

Key properties of current validated flow:
- Coverage loop and sequencing loop are both active and validated in topology checks.
- Coverage patch actions support structured source attachment (`attach_candidate_sources`).
- End node model config includes required workflow-mode defaults (`base_used`, sampling keys).

## Retrieval Behavior

Two retrieval paths exist and are both valid:

1. Direct engine path (default for headless workflow runs)
- The engine reaches retrieval through `llm_service.py` and `chat_service.py` provider wiring.
- This path can query Milvus even when the HTTP RAG proxy is down.

2. HTTP proxy path (`services/rag_proxy/app.py` on `:8088`)
- Used when explicitly calling proxy endpoints/tests.

Operational implication:
- A running headless workflow can still be RAG-enabled without `:8088`, as long as Milvus/model-server and provider config are healthy.

## Redis State and Checkpoints

Workflow runtime keys are namespaced by `task_id`:

- `workflow:<task_id>:state`
- `workflow:<task_id>:nodes`
- `workflow:<task_id>:operator`
- `workflow:<task_id>:checkpoints` (sorted set)
- `workflow:<task_id>:checkpoint:<checkpoint_id>`

These are used for status, pause/resume, and rollback.

## Commands

Validate a template:

```bash
micromamba run -n layflow-ml scripts/headless.sh validate \
  --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```

Run a workflow:

```bash
micromamba run -n layflow-ml scripts/headless.sh run \
  --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json \
  --set thesis_topic="Ethnopharmacology of Sceletium tortuosum" \
  --set thesis_degree="PhD" \
  --set thesis_format="standard" \
  --set thesis_language="fr" \
  --set discipline_hint="Ethnopharmacologie"
```

Resume paused workflow:

```bash
micromamba run -n layflow-ml scripts/headless.sh resume-debug \
  --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json \
  --task-id <task_id>
```

Run validation tests for canonical templates:

```bash
PYTHONPATH=. pytest -q tests/test_workflow_templates_validate.py
```

## Anti-Patterns

- Do not commit secrets in workflow JSON (`api_key`, `apiKey`, bearer tokens).
- Do not bypass `CodeScanner` before sandbox execution.
- Do not assume `TreeNode._instances` is clean between runs.
- Do not treat `workflow_output/` as source-of-truth code.
- Do not edit generated bundle mirrors in `dist/` as canonical runtime source.

## Troubleshooting

Redis missing/unreachable:

```bash
redis-cli -p 6383 ping
```

Model server health:

```bash
curl http://127.0.0.1:8005/health
```

Milvus connectivity:

```bash
python -c "from pymilvus import connections; connections.connect('default', uri='http://127.0.0.1:19530'); print('OK')"
```

Template schema/graph sanity:

```bash
jq empty app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
micromamba run -n layflow-ml scripts/headless.sh validate --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
```

## Related Docs

- `docs/REPO_CONSOLIDATION_PLAN.md`
- `docs/REPO_ORGANIZATION.md`
- `docs/RAG_TESTING.md`
- `app/engine/AGENTS.md`
