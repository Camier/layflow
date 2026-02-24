#!/usr/bin/env python3
import sys
sys.path.insert(0, "backend")
import asyncio
from app.rag.get_embedding import get_embeddings_from_httpx
from app.db.milvus import MilvusManager
from app.db.milvus_strategies import DualThenRerankStrategy

async def main():
    query = "ethnopharmacology indigenous knowledge"
    dense_vecs = await get_embeddings_from_httpx([query], endpoint="embed_text")
    if not dense_vecs:
        print("Failed to get embeddings")
        return
    print(f"Query: {query}")
    
    manager = MilvusManager()
    strategy = DualThenRerankStrategy(manager)
    data = {"dense_vecs": dense_vecs, "sparse_query": {}}
    results, timing = strategy.search("colpali_kanna_128", data, topk=20)
    
    print(f"Retrieved {len(results)} hits")
    print("\nTop 20 hits:")
    for i, hit in enumerate(results):
        score = hit.get('score', 0)
        file_id = hit.get('file_id', 'N/A')
        page = hit.get('page_number', 'N/A')
        image_id = hit.get('image_id', 'N/A')
        print(f"{i+1:2d}. score={score:.2f} | file={file_id[:80]}... | page={page}")
    
    # Check if files exist in datalab_extraction
    import os
    base = "datalab_extraction"
    if os.path.exists(base):
        print("\nChecking file existence in datalab_extraction:")
        for hit in results[:5]:
            file_id = hit.get('file_id', '')
            # Look for PDF or directory
            # File IDs might correspond to directory names
            path = os.path.join(base, file_id)
            if os.path.exists(path):
                print(f"  ✓ {file_id}")
            else:
                # Search for any matching directory
                matches = [d for d in os.listdir(base) if file_id in d]
                if matches:
                    print(f"  ~ {file_id} -> {matches[0]}")
                else:
                    print(f"  ✗ {file_id} (not found)")

if __name__ == "__main__":
    asyncio.run(main())
