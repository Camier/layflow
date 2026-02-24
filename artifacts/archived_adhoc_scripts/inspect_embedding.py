#!/usr/bin/env python3
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))
from app.core.config import settings
import httpx
import asyncio


async def main():
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{settings.model_server_url}/embed_text",
            json={"queries": ["ethnopharmacology indigenous knowledge"]},
        )
        resp.raise_for_status()
        data = resp.json()
        print("Response keys:", data.keys())
        embeddings = data.get("embeddings")
        if embeddings:
            print(f"Number of queries: {len(embeddings)}")
            for i, query_emb in enumerate(embeddings):
                print(f"  Query {i}: {len(query_emb)} token embeddings")
                if query_emb:
                    print(f"    First token embedding length: {len(query_emb[0])}")
                    print(
                        f"    First token embedding first 5 values: {query_emb[0][:5]}"
                    )
                    # print shape of all tokens
                    shapes = [len(tok) for tok in query_emb]
                    print(f"    Token lengths: {shapes}")
                    # check if all tokens same length
                    if len(set(shapes)) == 1:
                        print(f"    All tokens have dimension {shapes[0]}")
                    else:
                        print(f"    Warning: varying token dimensions")
        else:
            print("No embeddings in response")


if __name__ == "__main__":
    asyncio.run(main())
