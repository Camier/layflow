#!/usr/bin/env python3
"""Debug retrieval: directly call MilvusManager methods."""

import sys
import os
import random
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

# Enable debug logging
logging.basicConfig(level=logging.DEBUG)
os.environ["RAG_DEBUG_RETRIEVAL"] = "1"

from app.db.milvus import milvus_client
from app.db.milvus_strategies import DenseRetrievalStrategy, DualThenRerankStrategy


def test_raw_milvus_search():
    """Direct pymilvus search to verify hits."""
    from pymilvus import connections, Collection

    connections.connect(alias="default", uri="http://127.0.0.1:19530")
    coll = Collection("colpali_kanna_128")
    dummy_vec = [[random.random() for _ in range(128)]]
    search_params = {"metric_type": "IP", "params": {"ef": 10}}
    results = coll.search(
        dummy_vec,
        "vector",
        search_params,
        limit=5,
        output_fields=["file_id", "page_number", "image_id"],
    )
    print(f"Raw pymilvus search hits: {len(results)}")
    for i, hits in enumerate(results):
        for hit in hits:
            print(
                f"  score={hit.score}, file_id={hit.entity.get('file_id')}, page={hit.entity.get('page_number')}"
            )
    return results


def test_milvus_manager_search():
    """Use MilvusManager.search with raw list."""
    manager = milvus_client._get_inner()
    collection = "colpali_kanna_128"
    data = [[random.random() for _ in range(128)]]
    print(f"\n--- MilvusManager.search with raw list ---")
    results = manager.search(collection, data, topk=5, return_timing=False)
    print(f"Results length: {len(results)}")
    for r in results[:3]:
        print(f"  {r}")
    if isinstance(results, tuple):
        results, timing = results
        print(f"Timing: {timing}")


def test_dense_strategy():
    """Direct DenseRetrievalStrategy."""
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


def test_dual_strategy():
    """Direct DualThenRerankStrategy."""
    manager = milvus_client._get_inner()
    collection = "colpali_kanna_128"
    data = [[random.random() for _ in range(128)]]
    strategy = DualThenRerankStrategy(manager)
    print(f"\n--- DualThenRerankStrategy.search ---")
    results, timing = strategy.search(collection, data, topk=5)
    print(f"Results length: {len(results)}")
    for r in results[:3]:
        print(f"  {r}")
    print(f"Timing: {timing}")


def test_manager_dense_approx():
    """Call _dense_approx_recall_pages directly."""
    manager = milvus_client._get_inner()
    collection = "colpali_kanna_128"
    dense_vecs = [[random.random() for _ in range(128)]]
    print(f"\n--- _dense_approx_recall_pages ---")
    pages = manager._dense_approx_recall_pages(collection, dense_vecs, limit=50)
    print(f"Pages returned: {len(pages)}")
    for fid, pn, score in pages[:5]:
        print(f"  file={fid}, page={pn}, score={score}")


def test_manager_search_with_retry():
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
            for hit in token_hits[:2]:
                print(f"    hit type: {type(hit)}")
                # Try to extract entity
                from app.db.milvus import _hit_entity

                entity = _hit_entity(hit)
                print(f"    entity: {entity}")
    else:
        print("No results")


if __name__ == "__main__":
    test_raw_milvus_search()
    test_milvus_manager_search()
    test_dense_strategy()
    test_dual_strategy()
    test_manager_dense_approx()
    test_manager_search_with_retry()
