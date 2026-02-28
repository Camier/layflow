# RAG Proxy Service

Small FastAPI service exposing a workflow-friendly `/rag` HTTP endpoint while delegating retrieval to layflow providers.

## WHERE TO LOOK
| Task | Location | Notes |
|------|----------|-------|
| Service entrypoint | `services/rag_proxy/app.py` | Includes usage string + env var contract. |
| Dependencies | `services/rag_proxy/requirements.txt` | Assumes a micromamba env in some deployments. |

## CONFIG (ENV VARS)
- `MILVUS_URI` (default `http://127.0.0.1:19530`)
- `MODEL_SERVER_URL` (default `http://127.0.0.1:8005`)
- `RAG_VECTOR_SEARCH_PROVIDER`, `RAG_EVIDENCE_BLOCKS_PROVIDER`
- `RAG_EVIDENCE_BLOCKS_COLLECTION`, `RAG_BASE_ID_MAP_JSON`
- `RAG_EVIDENCE_BLOCKS_DATALAB_ROOT` (defaults to this workspace `datalab_extraction/`)

## COMMANDS
```bash
cd services/rag_proxy
PYTHONNOUSERSITE=1 uvicorn app:app --host 127.0.0.1 --port 8088
```
