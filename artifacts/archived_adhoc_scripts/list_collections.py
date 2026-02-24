#!/usr/bin/env python3
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.core.config import settings

# Ensure MILVUS_URI is set
if not settings.milvus_uri:
    print("MILVUS_URI not set, checking environment...")
    milvus_uri = os.getenv("MILVUS_URI")
    if not milvus_uri:
        print("ERROR: MILVUS_URI not configured")
        sys.exit(1)
    settings.milvus_uri = milvus_uri

from app.db.milvus import MilvusManager


async def main():
    manager = MilvusManager()
    # List collections
    collections = await manager.list_collections()
    print(f"Found {len(collections)} collections:")
    for coll in collections:
        print(f"  - {coll}")
        # describe collection to get schema
        try:
            desc = await manager.client.describe_collection(coll)
            # find vector field dimension
            for field in desc.get("fields", []):
                if (
                    field.get("type") == "FloatVector"
                    or field.get("type") == "FLOAT_VECTOR"
                ):
                    dim = field.get("params", {}).get("dim")
                    print(f"    Vector field: {field.get('name')}, dimension: {dim}")
        except Exception as e:
            print(f"    Error describing: {e}")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
