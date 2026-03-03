> **Note**: This README is for human developers. For AI agent context, see [AGENTS.md](./AGENTS.md).


# RAG Proxy Guide

Last updated: 2026-02-26

Purpose:
- Document the lightweight proxy service used by workflows for retrieval.

## Service

- Entrypoint: `services/rag_proxy/app.py`
- Endpoint: `POST /rag` (workflow-facing retrieval request)

## Run

```bash
cd services/rag_proxy
PYTHONNOUSERSITE=1 uvicorn app:app --host 127.0.0.1 --port 8088
```

## Main Env Vars

- `MILVUS_URI`
- `MODEL_SERVER_URL`
- `RAG_VECTOR_SEARCH_PROVIDER`
- `RAG_EVIDENCE_BLOCKS_PROVIDER`
- `RAG_EVIDENCE_BLOCKS_COLLECTION`
- `RAG_BASE_ID_MAP_JSON`
- `RAG_EVIDENCE_BLOCKS_DATALAB_ROOT`

## Related

- `services/rag_proxy/AGENTS.md`
