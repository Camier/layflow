#!/usr/bin/env python3
"""
Compare dense retrieval paths:
1. DenseRetrievalStrategy.search (working)
2. MilvusManager._dense_approx_recall_pages (currently zero hits)
"""

import sys

sys.path.insert(0, "/LAB/@thesis/layflow/backend")

from app.core.config import settings

settings.rag_debug_retrieval = True

import numpy as np
from app.db.milvus_strategies import DenseRetrievalStrategy
from app.db.milvus import MilvusManager


def main():
    collection_name = "colpali_kanna_128"
    topk = 5
    # random query vector
    np.random.seed(42)
    random_vector = np.random.randn(128).astype(np.float32).tolist()

    # 1. DenseRetrievalStrategy
    print("=== DenseRetrievalStrategy ===")
    manager = MilvusManager()
    dense_strategy = DenseRetrievalStrategy(manager)
    data = {"dense_vecs": [random_vector]}
    results, timing = dense_strategy.search(collection_name, data, topk)
    print(f"Results count: {len(results)}")
    for r in results[:3]:
        print(f"  {r}")
    print(f"Timing: {timing}")

    # 2. Direct _dense_approx_recall_pages with same parameters as dual strategy
    print("\n=== MilvusManager._dense_approx_recall_pages ===")
    limit = min(
        max(topk * 10, settings.rag_search_limit_min), settings.rag_search_limit_cap
    )
    candidates = manager._dense_approx_recall_pages(
        patch_collection_name=collection_name,
        dense_vecs=[random_vector],
        limit=limit,
        ef_override=None,
    )
    print(f"Candidates count: {len(candidates)}")
    for c in candidates[:5]:
        print(f"  {c}")

    # 3. Also call _sparse_recall_pages to see if sparse returns anything
    print("\n=== Sparse recall (empty query) ===")
    sparse_candidates = manager._sparse_recall_pages(
        pages_sparse_collection=manager._pages_sparse_collection_name(collection_name),
        sparse_query={},
        limit=limit,
    )
    print(f"Sparse candidates count: {len(sparse_candidates)}")

    # 4. Simulate dual strategy path: sparse_ranked empty, fallback to dense
    print("\n=== Simulating dual strategy fallback ===")
    if not sparse_candidates:
        print("sparse_ranked empty -> fallback")
        candidates2 = manager._dense_approx_recall_pages(
            patch_collection_name=collection_name,
            dense_vecs=[random_vector],
            limit=limit,
            ef_override=None,
        )
        print(f"Fallback candidates count: {len(candidates2)}")

    # 5. Enable debug prints from _hit_entity
    print("\n=== Enabling extra debug ===")
    import app.db.milvus as milvus_module

    original_hit_entity = milvus_module._hit_entity

    def debug_hit_entity(hit):
        result = original_hit_entity(hit)
        print(
            f"DEBUG _hit_entity called: hit type {type(hit)}, entity keys {list(result.keys()) if isinstance(result, dict) else result}"
        )
        return result

    milvus_module._hit_entity = debug_hit_entity

    # Run again
    candidates3 = manager._dense_approx_recall_pages(
        patch_collection_name=collection_name,
        dense_vecs=[random_vector],
        limit=limit,
        ef_override=None,
    )
    print(f"After debug patch candidates count: {len(candidates3)}")


if __name__ == "__main__":
    main()
