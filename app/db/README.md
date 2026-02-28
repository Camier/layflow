# DB Module Guide

Last updated: 2026-02-26

Purpose:
- Provide a quick orientation for persistence and retrieval code.

## Key Files

- `app/db/milvus.py`
  - Milvus manager and vector search orchestration.
- `app/db/milvus_strategies.py`
  - Retrieval strategy implementations.
- `app/db/vector_db.py`
  - Vector DB wrapper used by higher-level services.
- `app/db/mongo.py`
  - Async Mongo connection lifecycle.
- `app/db/redis.py`
  - Redis client and connectivity setup.
- `app/retrieval/convert_file.py`
  - MinIO upload and object-path generation for assets.
- `app/db/repositories/file.py`
  - Persists file/image MinIO metadata (`minio_filename`, `minio_url`).
- `app/db/repositories/repository_manager.py`
  - Repository dependency container and access point.

## Conventions

- Route repository access through `repository_manager`.
- Treat Mongo repositories as primary for new backend features.

## Related

- `app/db/AGENTS.md`
