# RAG Module Guide

Last updated: 2026-02-26

Purpose:
- Map retrieval and evidence-formatting utilities under `app/retrieval/`.

## Key Files

- `app/retrieval/evidence_ledger.py`
  - Evidence ledger assembly for grounded responses.
- `app/retrieval/citation_integrity.py`
  - Citation/anchor integrity checks.
- `app/retrieval/get_embedding.py`
  - Embedding providers and request adapters.
- `app/retrieval/convert_file.py`
  - File conversion and ingestion helpers.
- `app/retrieval/evidence_assets.py`
  - Figure/table asset lookup and hydration.
- `app/retrieval/utils.py`
  - Path and metadata helpers for data-root lookups.

## Runtime Notes

- Embeddings are configured through `MODEL_SERVER_URL` and related env vars.
- Keep data-root assumptions aligned with `EXTERNAL_DATA_ROOT`.

## Related

- `app/retrieval/AGENTS.md`
