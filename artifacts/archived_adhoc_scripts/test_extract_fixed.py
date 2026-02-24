#!/usr/bin/env python3
import sys
import os
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from typing import Any
from app.db.milvus import milvus_client
from app.db.milvus_strategies import RetrievalStrategy
import random

# Enable debug logging
logging.basicConfig(
    level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


# Dummy subclass
class DummyStrategy(RetrievalStrategy):
    def search(self, collection_name: str, data: Any, topk: int):
        pass


manager = milvus_client._get_inner()
collection = "colpali_kanna_128"
dense_vecs = [[random.random() for _ in range(128)]]

logger.info(f"Searching collection {collection}...")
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
            print(f"\n--- Hit {i} ---")
            print(f"Hit type: {type(hit)}")
            print(f"Hit.entity: {hit.entity}")
            print(f"Hit.fields: {getattr(hit, 'fields', None)}")
            entity = strategy._extract_entity(hit)
            print(f"_extract_entity result: {entity}")
            fid = entity.get("file_id")
            pn = entity.get("page_number")
            print(f"file_id={fid}, page_number={pn}")
            print()
else:
    print("No results returned")
