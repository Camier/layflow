#!/usr/bin/env python3
"""Test RAG retrieval using the vector search provider."""

import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.core.rag.provider_registry import get_vector_search_provider


async def test_retrieval():
    print("Testing RAG retrieval...")
    provider = get_vector_search_provider()
    # baseId from workflow template
    base_id = "colpali_kanna_128"
    # dummy query vector (128-dim zeros)
    import random

    query_vecs = [[random.random() for _ in range(128)] for _ in range(1)]
    top_k = 5
    print(f"Searching base_id={base_id} with top_k={top_k}")
    try:
        scores = await provider.search(base_id=base_id, data=query_vecs, top_k=top_k)
        print(f"Retrieved {len(scores)} candidates")
        for i, score in enumerate(scores[:3]):
            print(
                f"  [{i}] file_id={score.get('file_id')}, page={score.get('page_number')}, score={score.get('score')}"
            )
        if not scores:
            print("WARNING: Zero candidates returned")
            # examine provider details
            print(f"Provider type: {type(provider)}")
            # maybe check if base exists
            if hasattr(provider, "base_exists"):
                exists = await provider.base_exists(base_id)
                print(f"base_exists: {exists}")
    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(test_retrieval())
