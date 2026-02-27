# DB Module Guide

Last updated: 2026-02-19

Purpose:
- Provide a quick orientation for persistence and retrieval code.

## Key Files

- `backend/app/db/milvus.py`
  - Milvus manager and vector search orchestration.
- `backend/app/db/milvus_strategies.py`
  - Retrieval strategy implementations.
- `backend/app/db/vector_db.py`
  - Vector DB wrapper used by higher-level services.
- `backend/app/db/mongo.py`
  - Async Mongo connection lifecycle.
- `backend/app/db/redis.py`
  - Redis client and connectivity setup.
- `backend/app/retrieval/convert_file.py`
  - MinIO upload and object-path generation for assets.
- `backend/app/db/repositories/file.py`
  - Persists file/image MinIO metadata (`minio_filename`, `minio_url`).
- `backend/app/db/repositories/repository_manager.py`
  - Repository dependency container and access point.

## Conventions

- Route repository access through `repository_manager`.
- Treat Mongo repositories as primary for new backend features.

## Related

- `backend/app/db/AGENTS.md`
