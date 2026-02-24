#!/usr/bin/env python3
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.core.config import settings

if not settings.milvus_uri:
    milvus_uri = os.getenv("MILVUS_URI")
    if not milvus_uri:
        print("ERROR: MILVUS_URI not configured")
        sys.exit(1)
    settings.milvus_uri = milvus_uri

from pymilvus import MilvusClient
import asyncio
import httpx


async def check_embedding_dimension():
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.model_server_url}/embed_text",
                json={"queries": ["test query"]},
            )
            resp.raise_for_status()
            data = resp.json()
            embeddings = data.get("embeddings", [])
            if embeddings:
                dim = len(embeddings[0])
                print(f"Model server embedding dimension: {dim}")
                return dim
            else:
                print("No embeddings returned")
                return None
    except Exception as e:
        print(f"Failed to query model server: {e}")
        return None


def list_collections():
    client = MilvusClient(uri=settings.milvus_uri)
    collections = client.list_collections()
    print(f"Found {len(collections)} collections:")
    for coll in collections:
        try:
            desc = client.describe_collection(coll)
            for field in desc.get("fields", []):
                if field.get("type") in ("FloatVector", "FLOAT_VECTOR"):
                    dim = field.get("params", {}).get("dim")
                    print(f"  {coll}: vector field '{field.get('name')}' dim={dim}")
        except Exception as e:
            print(f"  {coll}: error describing: {e}")


async def main():
    print("=== Diagnostic ===")
    print(f"Embedding model: {settings.embedding_model}")
    print(f"Model server URL: {settings.model_server_url}")
    print(f"Milvus URI: {settings.milvus_uri}")
    print()
    await check_embedding_dimension()
    print()
    list_collections()


if __name__ == "__main__":
    asyncio.run(main())
