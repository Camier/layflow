#!/usr/bin/env python3
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.db.milvus import milvus_client
import random

manager = milvus_client._get_inner()
collection = "colpali_kanna_128"
dense_vecs = [[random.random() for _ in range(128)]]

results = manager._search_with_retry(
    collection,
    dense_vecs,
    anns_field="vector",
    limit=2,
    output_fields=["file_id", "page_number", "image_id"],
    search_params={"metric_type": "IP", "params": {"ef": 10}},
)

if results:
    for i, token_hits in enumerate(results):
        for hit in token_hits[:2]:
            print(f"Hit type: {type(hit)}")
            print(f"  dir: {[a for a in dir(hit) if not a.startswith('_')]}")
            # Try to get entity
            if hasattr(hit, "entity"):
                print(f"  entity: {hit.entity}")
            if hasattr(hit, "fields"):
                print(f"  fields: {hit.fields}")
            if hasattr(hit, "row"):
                print(f"  row: {hit.row}")
            if hasattr(hit, "get"):
                print(f"  get('entity'): {hit.get('entity')}")
            # Check for distance/score
            print(f"  distance: {getattr(hit, 'distance', None)}")
            print(f"  score: {getattr(hit, 'score', None)}")
            print()
