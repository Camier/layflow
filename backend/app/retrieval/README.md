# RAG Module Guide

Last updated: 2026-02-19

Purpose:
- Map retrieval and evidence-formatting utilities under `backend/app/rag/`.

## Key Files

- `backend/app/rag/evidence_ledger.py`
  - Evidence ledger assembly for grounded responses.
- `backend/app/rag/citation_integrity.py`
  - Citation/anchor integrity checks.
- `backend/app/rag/get_embedding.py`
  - Embedding providers and request adapters.
- `backend/app/rag/convert_file.py`
  - File conversion and ingestion helpers.
- `backend/app/rag/evidence_assets.py`
  - Figure/table asset lookup and hydration.
- `backend/app/rag/utils.py`
  - Path and metadata helpers for data-root lookups.

## Runtime Notes

- Embeddings are configured through `MODEL_SERVER_URL` and related env vars.
- Keep data-root assumptions aligned with `EXTERNAL_DATA_ROOT`.

## Related

- `backend/app/rag/AGENTS.md`
