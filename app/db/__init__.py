"""Database clients and repositories package.

This package provides database access abstractions:
    - mongo.py: MongoDB client (Motor async)
    - redis.py: Redis client for caching and streams
    - milvus.py: Milvus vector database manager
    - milvus_strategies.py: Retrieval strategies for Milvus
    - vector_db.py: Vector DB abstraction layer
    - cache.py: Caching utilities
    - db_utils.py: Database utilities
    - repositories/: Repository pattern implementations
        - repository_manager.py: Central repository access
        - conversation.py: Conversation persistence
        - chatflow.py: Chatflow persistence
        - file.py: File metadata

Usage:
    from app.db.redis import redis
    from app.db.mongo import get_mongo_client
    from app.db.milvus import VectorDBClientWrapper
    from app.db.repositories.repository_manager import get_repository_manager
"""

__all__ = []
