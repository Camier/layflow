#!/usr/bin/env python3
"""Debug retrieval with new debug prints."""

import sys
import os
import random
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

# Enable debug logging
logging.basicConfig(level=logging.DEBUG)
os.environ["RAG_DEBUG_RETRIEVAL"] = "1"

from app.db.milvus import milvus_client
from app.db.milvus_strategies import DenseRetrievalStrategy


def test_dense_strategy_debug():
    """Direct DenseRetrievalStrategy with debug."""
    manager = milvus_client._get_inner()
    collection = "colpali_kanna_128"
    data = [[random.random() for _ in range(128)]]
    strategy = DenseRetrievalStrategy(manager)
    print(f"\n--- DenseRetrievalStrategy.search ---")
    results, timing = strategy.search(collection, data, topk=5)
    print(f"Results length: {len(results)}")
    for r in results[:3]:
        print(f"  {r}")
    print(f"Timing: {timing}")


def test_raw_search_with_retry():
    """Call _search_with_retry directly."""
    manager = milvus_client._get_inner()
    collection = "colpali_kanna_128"
    dense_vecs = [[random.random() for _ in range(128)]]
    print(f"\n--- _search_with_retry ---")
    results = manager._search_with_retry(
        collection,
        dense_vecs,
        anns_field="vector",
        limit=10,
        output_fields=["file_id", "page_number", "image_id"],
        search_params={"metric_type": "IP", "params": {"ef": 10}},
    )
    print(f"Results type: {type(results)}")
    if results:
        print(f"Number of token_hits lists: {len(results)}")
        for i, token_hits in enumerate(results):
            print(f"  token_hits[{i}] length: {len(token_hits)}")
            for j, hit in enumerate(token_hits[:2]):
                print(f"    hit[{j}] type: {type(hit)}")
                print(f"    hit[{j}] repr: {repr(hit)}")
                # Try to extract entity using milvus._hit_entity
                from app.db.milvus import _hit_entity

                entity = _hit_entity(hit)
                print(f"    entity: {entity}")
    else:
        print("No results")


if __name__ == "__main__":
    test_raw_search_with_retry()
    test_dense_strategy_debug()
