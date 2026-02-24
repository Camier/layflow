#!/usr/bin/env python3
"""Quick test of Milvus connection and collection status."""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from pymilvus import connections, utility

# Connect to Milvus
MILVUS_URI = "http://127.0.0.1:19530"
print(f"Connecting to Milvus at {MILVUS_URI}")
try:
    connections.connect(alias="default", uri=MILVUS_URI)
    print("✓ Connected")
except Exception as e:
    print(f"✗ Connection failed: {e}")
    sys.exit(1)

# List collections
collections = utility.list_collections()
print(f"Found {len(collections)} collections:")
for col in collections:
    print(f"  - {col}")
    # Get entity count
    try:
        # For pymilvus >= 2.6.0, use collection.num_entities
        from pymilvus import Collection
        coll = Collection(col)
        count = coll.num_entities
        print(f"    entities: {count}")
    except Exception as e:
        print(f"    error getting stats: {e}")

# Check specific collection
TARGET_COL = "colpali_kanna_128"
if TARGET_COL in collections:
    print(f"\n✓ Target collection '{TARGET_COL}' exists.")
    # Load collection
    from pymilvus import Collection

    coll = Collection(TARGET_COL)
    # Get stats via collection.num_entities
    count = coll.num_entities
    print(f"  row_count: {count}")
    # Try a simple search (dummy vector)
    import random

    dummy_vec = [[random.random() for _ in range(128)]]  # assume 128-dim
    try:
        search_params = {"metric_type": "IP", "params": {"ef": 10}}
        results = coll.search(
            dummy_vec,
            "vector",
            search_params,
            limit=5,
            output_fields=["file_id", "page_number", "image_id"],
        )
        print(f"  Search test returned {len(results)} hits")
        for i, hits in enumerate(results):
            for hit in hits:
                print(
                    f"    hit: score={hit.score}, file_id={hit.entity.get('file_id')}, page={hit.entity.get('page_number')}"
                )
    except Exception as e:
        print(f"  Search failed: {e}")
else:
    print(f"\n✗ Target collection '{TARGET_COL}' not found.")
    # List collections that might be related
    print("Related collections:")
    for col in collections:
        if "colpali" in col or "kanna" in col or "thesis" in col:
            print(f"  - {col}")

# Test _extract_entity method
print("\n--- Testing _extract_entity method ---")
from app.db.milvus_strategies import RetrievalStrategy


class DummyManager:
    pass


strategy = RetrievalStrategy(DummyManager())


# Simulate a hit as returned by pymilvus search
class MockHit:
    def __init__(self, score, entity_dict):
        self.score = score
        self.entity = entity_dict

    def get(self, key, default=None):
        return getattr(self, key, default)


hit = MockHit(0.85, {"file_id": "doc1", "page_number": 42, "image_id": "img123"})
entity = strategy._extract_entity(hit)
print(f"MockHit extraction: {entity}")
score = strategy._extract_score(hit)
print(f"Score extraction: {score}")

# Test with dict hit
hit_dict = {"score": 0.9, "entity": {"file_id": "doc2", "page_number": 7}}
entity2 = strategy._extract_entity(hit_dict)
print(f"Dict hit extraction: {entity2}")
score2 = strategy._extract_score(hit_dict)
print(f"Dict score extraction: {score2}")

print("\nDone.")
