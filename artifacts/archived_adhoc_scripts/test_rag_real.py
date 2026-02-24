#!/usr/bin/env python3
"""
Test RAG retrieval with real text query to verify hits > 0.
"""

import asyncio
import sys
import os
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.core.config import settings

settings.rag_debug_retrieval = True


def describe_embedding(vec):
    """Helper to describe embedding shape."""
    if isinstance(vec, list):
        if vec and isinstance(vec[0], list):
            # Nested list: token-level embeddings
            return f"token-level shape ({len(vec)} tokens, each {len(vec[0])} dim)"
        else:
            return f"flat vector length {len(vec)}"
    return f"type {type(vec).__name__}"


async def test_rag_hits():
    from app.rag.get_embedding import get_embeddings_from_httpx, get_sparse_embeddings
    from app.db.milvus import MilvusManager
    from app.db.milvus_strategies import DualThenRerankStrategy, RetrievalStrategy

    query = "ethnopharmacology indigenous knowledge"

    dense_vecs = await get_embeddings_from_httpx([query], endpoint="embed_text")
    if not dense_vecs:
        print("ERROR: Failed to get dense embeddings")
        return False
    print(f"Raw dense embedding: {describe_embedding(dense_vecs[0])}")
    # Show token-level shape
    if isinstance(dense_vecs[0], list) and isinstance(dense_vecs[0][0], list):
        print(f"  token count = {len(dense_vecs[0])}, dim per token = {len(dense_vecs[0][0])}")
    elif isinstance(dense_vecs[0], list) and isinstance(dense_vecs[0][0], (int, float, np.floating, np.integer)):
        print(f"  already flat, length = {len(dense_vecs[0])}")

    # Apply pooling (same as in RetrievalStrategy) for verification
    pooled = RetrievalStrategy._pool_dense_vectors(dense_vecs)
    print(f"After pooling: {describe_embedding(pooled[0])}")
    if isinstance(pooled[0], list):
        print(f"  pooled length = {len(pooled[0])}")
        # Ensure pooled length matches collection dimension (128)
        if len(pooled[0]) != 128:
            print(f"  WARNING: pooled length {len(pooled[0])} != 128 (collection dim)")

    sparse_embs = await get_sparse_embeddings([query])
    if not sparse_embs:
        print("WARNING: Failed to get sparse embeddings, will use empty dict")
        sparse_query = {}
    else:
        sparse_query = sparse_embs[0]
        print(f"Got sparse query with {len(sparse_query)} tokens")

    manager = MilvusManager()
    strategy = DualThenRerankStrategy(manager)

    data = {"dense_vecs": dense_vecs, "sparse_query": sparse_query}
    results, timing = strategy.search("colpali_kanna_128", data, topk=5)

    print(f"\nRetrieved {len(results)} hits")
    for i, hit in enumerate(results[:3]):
        print(f"  {i + 1}: {hit}")

    success = len(results) > 0
    if success:
        print("\n✅ RAG hits > 0 - issue resolved")
    else:
        print("\n❌ RAG hits = 0 - need further debugging")

    return success


if __name__ == "__main__":
    success = asyncio.run(test_rag_hits())
    sys.exit(0 if success else 1)
