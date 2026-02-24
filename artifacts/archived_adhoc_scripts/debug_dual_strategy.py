#!/usr/bin/env python3
"""
Debug DualThenRerankStrategy zero hits.
"""

import sys

sys.path.insert(0, "/LAB/@thesis/layflow/backend")

from app.core.config import settings

settings.rag_debug_retrieval = True

import numpy as np
from app.db.milvus import MilvusManager
from app.db.milvus_strategies import DualThenRerankStrategy

# Monkey-patch _dense_approx_recall_pages to log arguments
original_dense_approx = MilvusManager._dense_approx_recall_pages


def debug_dense_approx(self, patch_collection_name, dense_vecs, limit, ef_override):
    print(
        f"DEBUG _dense_approx_recall_pages called: collection={patch_collection_name}, dense_vecs shape={len(dense_vecs) if isinstance(dense_vecs, list) else '?'}, limit={limit}, ef_override={ef_override}"
    )
    if dense_vecs:
        print(
            f"  dense_vecs[0] type={type(dense_vecs[0])}, len={len(dense_vecs[0]) if isinstance(dense_vecs[0], list) else 'not list'}"
        )
    result = original_dense_approx(
        self, patch_collection_name, dense_vecs, limit, ef_override
    )
    print(f"  returned candidates: {len(result)}")
    return result


MilvusManager._dense_approx_recall_pages = debug_dense_approx

# Also patch _sparse_recall_pages
original_sparse = MilvusManager._sparse_recall_pages


def debug_sparse(self, pages_sparse_collection, sparse_query, limit):
    print(
        f"DEBUG _sparse_recall_pages called: collection={pages_sparse_collection}, sparse_query keys={len(sparse_query)}, limit={limit}"
    )
    result = original_sparse(self, pages_sparse_collection, sparse_query, limit)
    print(f"  returned candidates: {len(result)}")
    return result


MilvusManager._sparse_recall_pages = debug_sparse


def main():
    collection_name = "colpali_kanna_128"
    topk = 5
    np.random.seed(42)
    random_vector = np.random.randn(128).astype(np.float32).tolist()

    manager = MilvusManager()
    dual_strategy = DualThenRerankStrategy(manager)

    data = {"dense_vecs": [random_vector], "sparse_query": {}}

    print("=== DualThenRerankStrategy.search ===")
    results, timing = dual_strategy.search(collection_name, data, topk)
    print(f"Results count: {len(results)}")
    for r in results[:3]:
        print(f"  {r}")
    print(f"Timing: {timing}")

    # Also call _execute_strategy directly with logging
    print("\n=== Direct _execute_strategy call ===")
    from app.db.milvus_strategies import BaseSparseRerankStrategy

    # Create a dummy strategy instance to access method
    class DummyStrategy(BaseSparseRerankStrategy):
        pass

    dummy = DummyStrategy(manager)
    dense_vecs, sparse_query, ef_override = dummy._coerce_inputs(data)
    print(f"dense_vecs length: {len(dense_vecs)}")
    print(f"sparse_query length: {len(sparse_query)}")
    # We can't call _execute_strategy because it's protected, but we can inspect via dual_strategy._execute_strategy? Not accessible.
    # Instead, we can call dual_strategy.search again with extra logging.

    # Let's also examine what _pages_sparse_collection_name returns
    sparse_coll = manager._pages_sparse_collection_name(collection_name)
    print(f"Sparse collection name: {sparse_coll}")


if __name__ == "__main__":
    main()
