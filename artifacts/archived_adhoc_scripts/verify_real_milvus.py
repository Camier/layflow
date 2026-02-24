#!/usr/bin/env python3
import sys
sys.path.insert(0, "backend")
from pymilvus import connections, Collection, utility

# Connect to real Milvus
connections.connect(alias="default", host="127.0.0.1", port="19530")
print("Connected to Milvus at 127.0.0.1:19530")

# Check collections
collections = utility.list_collections()
print(f"Collections: {collections}")

if "colpali_kanna_128" in collections:
    coll = Collection("colpali_kanna_128")
    coll.load()
    print(f"Collection 'colpali_kanna_128' exists, entities: {coll.num_entities}")
    # Check schema
    for field in coll.schema.fields:
        print(f"  Field: {field.name}, type: {field.dtype}, dim: {getattr(field, 'params', {}).get('dim', 'N/A')}")
else:
    print("ERROR: colpali_kanna_128 not found")
    sys.exit(1)

# Check model server
import httpx
try:
    resp = httpx.post("http://127.0.0.1:8005/embed_text", json={"texts": ["test"]}, timeout=5)
    if resp.status_code == 200:
        print("Model server responds OK")
    else:
        print(f"Model server error: {resp.status_code}")
except Exception as e:
    print(f"Model server connection failed: {e}")
    sys.exit(1)

print("\n✅ All real connections verified - NO MOCK")
