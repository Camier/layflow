#!/usr/bin/env python3
"""Test vector_db_client search directly."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.db.vector_db import vector_db_client
import random


def test_search():
    collection = "colpali_kanna_128"
    # data shape: List[List[float]] (n_tokens, dim)
    dim = 128
    data = [[random.random() for _ in range(dim)] for _ in range(1)]
    print(f"Testing vector_db_client.search with collection={collection}")
    print(f"data shape: {len(data)} x {len(data[0])}")
    try:
        results = vector_db_client.search(collection, data, topk=5, return_timing=False)
        print(f"Results type: {type(results)}")
        if isinstance(results, tuple):
            # may return (results, timing)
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


if __name__ == "__main__":
    test_search()
