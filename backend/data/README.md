# Backend Data Guide

Last updated: 2026-02-19

Purpose:
- Explain non-code data assets used by backend RAG/eval workflows.

## Layout

- `backend/data/corpus/`
  - Corpus JSONL and image-manifest assets.
- `backend/data/metadata/`
  - Catalog metadata files.
- `backend/data/figures/`
  - Generated plotting/analysis figures.
- `backend/data/notes/`
  - Notes and schema references.
- `backend/data/pdfs/`
  - Source PDF set used for extraction/grounding.

## Top-Level Data Artifacts

- `corpus_manifest.jsonl`, `corpus_file_ids.json`, `id_mapping.json`
- `sweep_results_v1.jsonl`, `sweep_results_v2.jsonl`
- `cap_sweep_results.jsonl`, `drop_ratio_results.jsonl`
- `eval_results.json`

## Notes

- Treat this directory as data inputs/outputs, not importable application modules.
- Keep large raw corpora under `datalab_extraction/`; this directory holds backend-facing subsets and metadata.
