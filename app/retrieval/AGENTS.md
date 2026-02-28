# Retrieval

Evidence ledger, embedding client, file processing, and corpus utilities.

## STRUCTURE

```
retrieval/
├── evidence_ledger.py    # Citation-grade evidence container (~1210 LOC)
├── evidence_assets.py    # Figure/table/image asset hydration
├── bibliography.py       # APA/IEEE bibliography formatting
├── citation_integrity.py # [E##] anchor validation + auto-repair
├── get_embedding.py      # Embedding client (local model server or Jina v4)
├── utils.py              # normalize_multivector, downsample_multivector, helpers
├── convert_file.py       # PDF/image ingestion helpers
├── message.py            # find_depth_parent_message helper
└── thesis_images.py      # Thesis-specific image URL builders
```

## WHERE TO LOOK

| Task | File | Notes |
|------|------|-------|
| Evidence Ledger | `evidence_ledger.py` | Builds prompt-injected ledger + citation anchors |
| Asset hydration | `evidence_assets.py` | Figure/table/picture lookup from DataLab |
| Bibliography | `bibliography.py` | APA/IEEE source formatting |
| Citation validation | `citation_integrity.py` | Validates `[E##]` anchors, auto-repairs |
| Embedding client | `get_embedding.py` | Local `MODEL_SERVER_URL` or Jina v4 |
| Vector helpers | `utils.py` | `normalize_multivector`, `downsample_multivector` |
| PDF/image ingestion | `convert_file.py` | PDF → images, image preprocessing |

## CONFIG (ENV VARS)

| Env Var | Purpose |
|---------|---------|
| `MODEL_SERVER_URL` | Local embedding server (`/embed_text`) |
| `JINA_API_KEY` | Jina embeddings v4 (alternative to local) |
| `EXTERNAL_DATA_ROOT` | Filesystem root for DataLab extraction (default: `data`) |

## NOTES

- `evidence_ledger.py` is the largest file in the codebase (~1210 LOC). It is intentionally monolithic — it manages the full lifecycle of evidence items from retrieval hit to formatted prompt injection.
- `services/rag_proxy/app.py` embeds directly against `MODEL_SERVER_URL`; the main backend can switch between local and Jina via config.
- Citation integrity gating is workflow-mode only (controlled by `RAG_CITATION_INTEGRITY_GATE_ENABLED`).
