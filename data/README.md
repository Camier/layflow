# Backend Data Guide

Last updated: 2026-02-25

Purpose:
- Explain non-code data assets used by backend RAG/eval workflows.

## Layout

- `backend/data/corpus/`
  - Corpus JSONL and image-manifest assets.
- `backend/data/metadata/`
  - Catalog metadata files.
- `backend/data/figures/`
  - Generated plotting/analysis figures.
- `backend/data/experiments/`
  - Evaluation and parameter-sweep outputs (non-runtime artifacts).
- `backend/data/notes/`
  - Notes and schema references.
- `backend/data/pdfs/`
  - Source PDF set used for extraction/grounding.
- `backend/data/logs/`
  - Canonical backend runtime log destination.

## Top-Level Data Artifacts

- `corpus_manifest.jsonl`, `corpus_file_ids.json`, `id_mapping.json`
- `backend/data/experiments/sweep_results_v1.jsonl`, `backend/data/experiments/sweep_results_v2.jsonl`
- `backend/data/experiments/cap_sweep_results.jsonl`, `backend/data/experiments/drop_ratio_results.jsonl`
- `backend/data/experiments/eval_results.json`

## Notes

- Treat this directory as data inputs/outputs, not importable application modules.
- Keep large raw corpora under `datalab_extraction/`; this directory holds backend-facing subsets and metadata.
- `settings.log_file` defaults to an absolute backend-local path:
  - `backend/data/logs/app.log`
  - This avoids CWD-dependent logging into repo-root `data/logs/`.
