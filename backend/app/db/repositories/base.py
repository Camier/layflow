from typing import Any, Dict, List, Optional, cast
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId
from bson.errors import InvalidId
from pymongo.results import UpdateResult


class BaseRepository:
    """Base repository with generic CRUD operations for MongoDB."""

    def __init__(self, db: AsyncIOMotorDatabase):
        self.db = db
        self.collection_name = self.__class__.__name__.lower().replace("repository", "")

    @property
    def collection(self):
        """Get the MongoDB collection for this repository."""
        return self.db[self.collection_name]

    async def find_by_id(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """Find a document by its ID."""
        try:
            return await self.collection.find_one({"_id": ObjectId(doc_id)})
        except InvalidId:
            # Handle string IDs
            return await self.collection.find_one({"_id": doc_id})

    async def find_one(self, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Find a single document matching the query."""
        return await self.collection.find_one(query)

    async def find_many(
        self,
        query: Optional[Dict[str, Any]] = None,
        sort: Optional[List[tuple]] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Find multiple documents matching the query."""
        query = query or {}
        cursor = cast(Any, self.collection.find(query or {}))

        if sort:
            cursor = cast(Any, cursor.sort(sort))
        if limit:
            cursor = cast(Any, cursor.limit(limit))

        return await cast(Any, cursor).to_list(length=limit or 1000)

    async def insert_one(self, data: Dict[str, Any]) -> str:
        """Insert a single document and return its ID."""
        result = await self.collection.insert_one(data)
        return str(result.inserted_id)

    async def update_one(
        self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False
    ) -> bool:
        """Update a single document. Returns True if modified."""
        result = await self.collection.update_one(
            query, {"$set": update}, upsert=upsert
        )
        return result.modified_count > 0 or (upsert and result.upserted_id)

    async def update_by_id(self, doc_id: str, update: Dict[str, Any]) -> bool:
        """Update a document by its ID."""
        try:
            obj_id = ObjectId(doc_id)
        except InvalidId:
            obj_id = doc_id
        return await self.update_one({"_id": obj_id}, update)

    async def delete_one(self, query: Dict[str, Any]) -> bool:
        """Delete a single document. Returns True if deleted."""
        result = await self.collection.delete_one(query)
        return result.deleted_count > 0

    async def delete_by_id(self, doc_id: str) -> bool:
        """Delete a document by its ID."""
        try:
            obj_id = ObjectId(doc_id)
        except InvalidId:
            obj_id = doc_id
        return await self.delete_one({"_id": obj_id})

    async def exists(self, query: Dict[str, Any]) -> bool:
        """Check if a document exists matching the query."""
        return await self.collection.count_documents(query, limit=1) > 0

    async def count(self, query: Optional[Dict[str, Any]] = None) -> int:
        """Count documents matching the query."""
        query = query or {}
        return await cast(Any, self.collection).count_documents(query)


class UserResourceRepository(BaseRepository):
    """Repository mixin for user-scoped resources with soft-delete and timestamp tracking.

    Centralizes the repeated patterns:
    - single_tenant_mode handling (username filtering)
    - is_delete filtering (soft delete)
    - last_modify_at timestamps
    """

    def _build_user_query(
        self, username: str, extra_filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Build query with single_tenant_mode logic, is_delete filter, and optional extra filters.

        Args:
            username: The username for tenant filtering (ignored in single_tenant_mode)
            extra_filters: Additional query filters to merge

        Returns:
            Complete query dict
        """
        from app.core.config import settings

        if settings.single_tenant_mode:
            query = {"is_delete": False}
        else:
            query = {"username": username, "is_delete": False}

        if extra_filters:
            query.update(extra_filters)

        return query

    def _get_user_resources(
        self, username: str, extra_filters: Optional[Dict[str, Any]] = None
    ) -> Any:
        """Get resources for user, sorted by last_modify_at DESC.

        Args:
            username: The username for tenant filtering
            extra_filters: Additional query filters

        Returns:
            MongoDB cursor sorted by last_modify_at DESC
        """
        query = self._build_user_query(username, extra_filters or {})
        return cast(Any, self.collection.find(query)).sort("last_modify_at", -1)

    async def _soft_delete(self, query: Dict[str, Any]) -> UpdateResult:
        """Soft delete by setting is_delete=True and updating last_modify_at.

        Args:
            query: Query to identify documents to soft-delete

        Returns:
            UpdateResult from MongoDB
        """
        from app.common.timezone import beijing_time_now

        return await self.collection.update_one(
            query,
            {
                "$set": {
                    "is_delete": True,
                    "last_modify_at": beijing_time_now(),
                }
            },
        )

    async def _touch(self, query: Dict[str, Any]) -> UpdateResult:
        """Update last_modify_at to current time.

        Args:
            query: Query to identify document to touch

        Returns:
            UpdateResult from MongoDB
        """
        from app.common.timezone import beijing_time_now

        return await self.collection.update_one(
            query, {"$set": {"last_modify_at": beijing_time_now()}}
        )
