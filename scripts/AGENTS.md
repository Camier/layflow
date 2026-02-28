# Operator Scripts

Handy entrypoints for running services and inspecting state in this workspace.

## STRUCTURE
```
scripts/
├── README.md
├── lib/                      # Shared shell helpers (env/redis/workflow defaults)
├── project_status.sh
├── docs_status.sh
├── release_smoke.sh
├── run_model_server.sh
├── run_litellm_proxy.sh
├── run_rag_proxy.sh
├── headless.sh
├── workflow_ctl.sh
├── test_rag_pipeline.py      # RAG pipeline smoke test
├── smoke_headless_pause_v5.sh
├── eval_gate.py
├── download_colqwen2_5.py
├── refresh_docs_bundle_hf_mcp.py
├── render_workflow_ascii.py
├── build_headless_bundle.sh
├── shell_ml.sh
└── inspect_milvus_collections.py
```

## WHERE TO LOOK
| Task | Script | Notes |
|------|--------|-------|
| General status snapshot | `scripts/project_status.sh` | Quick local diagnostics.
| Docs/tooling snapshot | `scripts/docs_status.sh` | Environment sanity checks.
| Start RAG proxy | `scripts/run_rag_proxy.sh` | Convenience wrapper around `services/rag_proxy`.
| Start model server | `scripts/run_model_server.sh` | Embedding/model server runner.
| Start LiteLLM proxy | `scripts/run_litellm_proxy.sh` | OpenAI-compatible proxy.
| Headless workflow run | `scripts/headless.sh` | Batch/headless driver.
| Open an ML-friendly shell | `scripts/shell_ml.sh` | Launch `zsh` inside the `layflow-ml` micromamba env.
| Retrieval eval checks | `scripts/eval_gate.py` | Readiness/eval gate helper.
| Eval artifact bookkeeping | `app/eval/RESULTS.md`, `app/eval/experiments.md` | Keep versioned audit trail for approved runs.
| Download ColQwen weights | `scripts/download_colqwen2_5.py` | Model asset helper.
| Refresh HF MCP docs block | `scripts/refresh_docs_bundle_hf_mcp.py` | Updates auto-generated section in docs bundle.
| Render workflow graph | `scripts/render_workflow_ascii.py` | ASCII visualization for workflow JSON with canonical template discovery.
| Build headless bundle | `scripts/build_headless_bundle.sh` | Packages the no-docker headless artifacts/requirements.
| Inspect Milvus | `scripts/inspect_milvus_collections.py` | Collection introspection/debug.

## TESTING

| Script | Purpose |
|--------|---------|
| `test_rag_pipeline.py` | RAG pipeline smoke test - validates embedding, vector search, evidence blocks, proxy endpoint |

## CONVENTIONS
- Scripts are operational; treat outputs as artifacts under `workflow_output/`.

## NOTES
- `scripts/shell_ml.sh` is a helper to get into a ML-friendly shell environment.
- `scripts/build_headless_bundle.sh` packages the headless runner and docs for offline sharing.
  It also regenerates `dist/layflow-headless/README.md` and `dist/layflow-headless/AGENTS.md`.
- `scripts/smoke_headless_pause_v5.sh` runs a minimal headless smoke and pauses for inspection.
- `scripts/lib/workflows.sh` is the SSOT for canonical workflow template path defaults used by wrappers.
- Prefer these scripts over ad-hoc commands when debugging multi-service wiring.
