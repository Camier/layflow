"""Database configuration settings."""

_pydantic = __import__("pydantic")
Field = _pydantic.Field


class DatabaseSettings:
    """Database connection settings for Redis, MongoDB, and Milvus."""

    # Redis settings
    redis_url: str = "localhost:6379"
    redis_dsn: str = Field(
        default="",
        description=(
            "Optional full redis:// DSN overriding redis_url/redis_password. "
            "If set, redis_url may be left as default."
        ),
    )
    redis_password: str = ""
    redis_task_db: int = 1
    redis_lock_db: int = 2

    # MongoDB settings
    mongodb_url: str = "localhost:27017"
    mongodb_db: str = "chat_mongodb"
    mongodb_root_username: str = ""
    mongodb_root_password: str = ""
    mongodb_pool_size: int = 50
    mongodb_min_pool_size: int = 10
    mongodb_startup_optional: bool = Field(
        default=False,
        description=(
            "If true, FastAPI startup will continue when MongoDB is unreachable. "
            "Use for retrieval-only/local troubleshooting flows."
        ),
    )

    # Milvus/Vector DB settings
    milvus_uri: str = Field(
        default="",
        description=(
            "Milvus connection URI, e.g., http://localhost:19530. "
            "Required only when vector DB operations are used."
        ),
    )
    vector_db: str = Field(
        default="milvus", description="Vector database backend: milvus"
    )
    hnsw_m: int = Field(
        default=48, ge=4, le=64, description="HNSW M parameter for Milvus index"
    )
    hnsw_ef_construction: int = Field(
        default=1024, ge=8, description="HNSW efConstruction for Milvus index"
    )
