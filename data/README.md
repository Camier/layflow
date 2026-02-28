# Backend Data Guide

Last updated: 2026-02-26

Purpose:
- Explain non-code data assets used by backend RAG/eval workflows.

## Layout

- `data/corpus/`
  - Corpus JSONL and image-manifest assets.
- `data/metadata/`
  - Catalog metadata files.
- `data/figures/`
  - Generated plotting/analysis figures.
- `data/experiments/`
  - Evaluation and parameter-sweep outputs (non-runtime artifacts).
- `data/notes/`
  - Notes and schema references.
- `data/pdfs/`
  - Source PDF set used for extraction/grounding.
- `data/logs/`
  - Canonical backend runtime log destination.

## Top-Level Data Artifacts

- `corpus_manifest.jsonl`, `corpus_file_ids.json`, `id_mapping.json`
- `data/experiments/sweep_results_v1.jsonl`, `data/experiments/sweep_results_v2.jsonl`
- `data/experiments/cap_sweep_results.jsonl`, `data/experiments/drop_ratio_results.jsonl`
- `data/experiments/eval_results.json`

## Notes

- Treat this directory as data inputs/outputs, not importable application modules.
- Keep large raw corpora under `datalab_extraction/`; this directory holds backend-facing subsets and metadata.
- `settings.log_file` defaults to `data/logs/app.log`.
