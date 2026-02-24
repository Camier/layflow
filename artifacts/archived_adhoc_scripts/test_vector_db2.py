#!/usr/bin/env python3
"""Test vector_db_client search with different data formats."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.db.vector_db import vector_db_client
import random


def test_search():
    collection = "colpali_kanna_128"
    dim = 128
    data = [[random.random() for _ in range(dim)] for _ in range(1)]
    print(f"Testing vector_db_client.search with collection={collection}")
    print(f"data shape: {len(data)} x {len(data[0])}")

    # Test 1: raw list (default mode dual_then_rerank)
    print("\n--- Test 1: raw list ---")
    try:
        results = vector_db_client.search(collection, data, topk=5, return_timing=False)
        print(f"Results type: {type(results)}")
        if isinstance(results, tuple):
            results, timing = results
            print(f"Timing: {timing}")
        print(
            f"Number of result groups: {len(results) if isinstance(results, list) else 'not list'}"
        )
        for i, group in enumerate(results):
            if isinstance(group, list):
                print(f"  Group {i}: {len(group)} hits")
                for j, hit in enumerate(group[:2]):
                    print(f"    Hit {j}: {hit}")
            else:
                print(f"  Group {i}: {group}")
    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()

    # Test 2: dict with dense_vecs and mode dense
    print("\n--- Test 2: dict with dense_vecs and mode dense ---")
    data_dict = {"dense_vecs": data, "mode": "dense"}
    try:
        results2 = vector_db_client.search(
            collection, data_dict, topk=5, return_timing=False
        )
        print(f"Results type: {type(results2)}")
        if isinstance(results2, tuple):
            results2, timing2 = results2
            print(f"Timing: {timing2}")
        print(
            f"Number of result groups: {len(results2) if isinstance(results2, list) else 'not list'}"
        )
        for i, group in enumerate(results2):
            if isinstance(group, list):
                print(f"  Group {i}: {len(group)} hits")
                for j, hit in enumerate(group[:2]):
                    print(f"    Hit {j}: {hit}")
            else:
                print(f"  Group {i}: {group}")
    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()

    # Test 3: dict with dense_vecs only (no mode)
    print("\n--- Test 3: dict with dense_vecs only ---")
    data_dict2 = {"dense_vecs": data}
    try:
        results3 = vector_db_client.search(
            collection, data_dict2, topk=5, return_timing=False
        )
        print(f"Results type: {type(results3)}")
        if isinstance(results3, tuple):
            results3, timing3 = results3
            print(f"Timing: {timing3}")
        print(
            f"Number of result groups: {len(results3) if isinstance(results3, list) else 'not list'}"
        )
        for i, group in enumerate(results3):
            if isinstance(group, list):
                print(f"  Group {i}: {len(group)} hits")
                for j, hit in enumerate(group[:2]):
                    print(f"    Hit {j}: {hit}")
            else:
                print(f"  Group {i}: {group}")
    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()

    # Test 4: dict with dense_vecs and sparse_vecs empty, mode hybrid
    print("\n--- Test 4: dict with dense_vecs and empty sparse_vecs, mode hybrid ---")
    data_dict3 = {"dense_vecs": data, "sparse_vecs": [], "mode": "hybrid"}
    try:
        results4 = vector_db_client.search(
            collection, data_dict3, topk=5, return_timing=False
        )
        print(f"Results type: {type(results4)}")
        if isinstance(results4, tuple):
            results4, timing4 = results4
            print(f"Timing: {timing4}")
        print(
            f"Number of result groups: {len(results4) if isinstance(results4, list) else 'not list'}"
        )
        for i, group in enumerate(results4):
            if isinstance(group, list):
                print(f"  Group {i}: {len(group)} hits")
                for j, hit in enumerate(group[:2]):
                    print(f"    Hit {j}: {hit}")
            else:
                print(f"  Group {i}: {group}")
    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    test_search()
