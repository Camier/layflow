#!/usr/bin/env python3
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))
from typing import Any

from app.db.milvus import milvus_client
import random
from app.db.milvus_strategies import RetrievalStrategy


# Dummy subclass
class DummyStrategy(RetrievalStrategy):
    def search(self, collection_name: str, data: Any, topk: int):
        pass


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

strategy = DummyStrategy(manager)

if results:
    for i, token_hits in enumerate(results):
        for hit in token_hits[:2]:
            print(f"Hit: {hit}")
            print(f"Hit type: {type(hit)}")
            print(f"Hit.entity: {hit.entity}")
            print(f"Hit.get('entity'): {hit.get('entity')}")
            entity = strategy._extract_entity(hit)
            print(f"_extract_entity result: {entity}")
            fid = entity.get("file_id")
            pn = entity.get("page_number")
            print(f"file_id={fid}, page_number={pn}")
            print()
