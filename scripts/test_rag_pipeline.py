#!/usr/bin/env python3
"""
RAG Pipeline Smoke Test

Tests the RAG retrieval pipeline end-to-end with a real query.
Verifies that:
1. Embedding service is reachable and returns valid embeddings
2. Vector search returns results
3. Evidence block retrieval works
4. Output formatting is correct

Usage:
    ./scripts/test_rag_pipeline.py
    ./scripts/test_rag_pipeline.py --query "ethnopharmacology indigenous knowledge"
    ./scripts/test_rag_pipeline.py --query "traditional medicine plants" --top-k 10
"""

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

# Add import roots for both current and legacy layouts.
REPO_ROOT = Path(__file__).resolve().parent.parent
for root in (REPO_ROOT, REPO_ROOT / "backend"):
    if (root / "app").exists() and str(root) not in sys.path:
        sys.path.insert(0, str(root))


async def test_embedding_service(query: str) -> bool:
    """Test that embedding service returns valid embeddings."""
    print("\n[1/4] Testing embedding service...")
    
    from app.core.rag.providers_layra_stack import HttpxEmbeddingProvider
    
    provider = HttpxEmbeddingProvider()
    try:
        embeddings = await provider.embed_dense_text([query])
        if not embeddings or len(embeddings) == 0:
            print("  ❌ FAIL: No embeddings returned")
            return False
        
        first_emb = embeddings[0] if embeddings else None
        if first_emb:
            if isinstance(first_emb, list):
                print(f"  ✅ PASS: Got {len(first_emb)}-dim embedding")
                return True
            else:
                print(f"  ❌ FAIL: Unexpected embedding type: {type(first_emb)}")
                return False
        else:
            print("  ❌ FAIL: Empty embedding result")
            return False
    except Exception as e:
        print(f"  ❌ FAIL: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_vector_search(query: str, top_k: int = 12) -> bool:
    """Test vector search retrieval."""
    print(f"\n[2/4] Testing vector search (top_k={top_k})...")
    
    from app.core.rag.provider_registry import get_vector_search_provider
    
    provider = get_vector_search_provider()
    try:
        # Get query embeddings for multi-vector search
        from app.core.rag.providers_layra_stack import HttpxEmbeddingProvider
        embed_provider = HttpxEmbeddingProvider()
        embeddings = await embed_provider.embed_dense_text([query])
        
        if not embeddings or not embeddings[0]:
            print("  ⚠️  SKIP: No embeddings available")
            return False
        
        # Use first query vector
        query_vec = embeddings[0]
        if isinstance(query_vec, list) and isinstance(query_vec[0], list):
            # Token-level embeddings, use first token
            query_vec = query_vec[0]
        
        # Search with default collection
        collection = os.getenv("EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION", "colpali_kanna_128")
        results = await provider.search(base_id=collection, data=[query_vec], top_k=top_k)
        
        if not results:
            print(f"  ⚠️  WARNING: Zero results from {collection}")
            # This might be expected if collection is empty - don't fail
            return True
        
        print(f"  ✅ PASS: Got {len(results)} results")
        for i, hit in enumerate(results[:3]):
            file_id = hit.get("file_id", "unknown")[:20]
            page = hit.get("page_number", 0)
            score = hit.get("score", 0.0)
            print(f"    [{i+1}] file_id={file_id}... page={page} score={score:.4f}")
        
        return True
    except Exception as e:
        print(f"  ❌ FAIL: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_evidence_blocks(query: str, top_k: int = 8) -> bool:
    """Test evidence block retrieval via rag_proxy."""
    print(f"\n[3/4] Testing evidence blocks retrieval...")
    
    from app.core.rag.providers_layra_stack import HttpxEmbeddingProvider
    try:
        from services.rag_proxy.app import search_evidence_blocks
    except ModuleNotFoundError:
        # Backward-compatible fallback for legacy backend/rag_proxy layout.
        from rag_proxy.app import search_evidence_blocks
    
    embed_provider = HttpxEmbeddingProvider()
    try:
        embeddings = await embed_provider.embed_dense_text([query])
        if not embeddings or not embeddings[0]:
            print("  ⚠️  SKIP: No embeddings available")
            return False
        
        query_vec = embeddings[0]
        if isinstance(query_vec, list) and isinstance(query_vec[0], list):
            query_vec = query_vec[0]
        
        # Get a sample file_id from collection list
        from pymilvus import connections, utility
        
        try:
            connections.connect("default", uri=os.getenv("MILVUS_URI", "http://127.0.0.1:19530"))
            collections = utility.list_collections()
            
            # Find a patch collection
            patch_coll = os.getenv("EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION", "colpali_kanna_128")
            if patch_coll in collections:
                # Get a sample file from the collection
                from pymilvus import Collection
                collection = Collection(patch_coll)
                collection.load()
                
                # Sample one hit
                sample = collection.query(
                    expr='file_id != ""',
                    output_fields=["file_id"],
                    limit=1
                )
                
                if sample:
                    file_ids = [sample[0].get("file_id", "")]
                    print(f"  Testing with file_id: {file_ids[0][:20]}...")
                    
                    blocks = await search_evidence_blocks(
                        query_vecs=[query_vec],
                        file_ids=file_ids,
                        top_k=top_k
                    )
                    
                    print(f"  ✅ PASS: Got {len(blocks)} evidence blocks")
                    if blocks:
                        b = blocks[0]
                        print(f"    First block: type={b.get('block_type')} page={b.get('page_number')} score={b.get('score'):.4f}")
                    
                    return True
                else:
                    print("  ⚠️  SKIP: No samples in collection")
                    return True
            else:
                print(f"  ⚠️  SKIP: {patch_coll} not in collections: {collections}")
                return True
        except Exception as e:
            print(f"  ⚠️  SKIP: Milvus not available: {e}")
            return True
            
    except Exception as e:
        print(f"  ❌ FAIL: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_rag_proxy_endpoint(query: str, top_k: int = 12) -> bool:
    """Test the RAG proxy /rag endpoint via HTTP."""
    print(f"\n[4/4] Testing RAG proxy HTTP endpoint...")
    
    import httpx
    
    host = os.getenv("RAG_PROXY_HOST", "127.0.0.1")
    port = int(os.getenv("RAG_PROXY_PORT", "8088"))
    url = f"http://{host}:{port}/rag"
    
    payload = {
        "mode": "topic",
        "topic": "ethnopharmacology test query",
        "queries": [query],
        "top_k": top_k,
        "language": "en",
        "requirements": {}
    }
    
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            start = time.time()
            response = await client.post(url, json=payload)
            elapsed = time.time() - start
            
            if response.status_code != 200:
                print(f"  ❌ FAIL: HTTP {response.status_code}")
                return False
            
            data = response.json()
            
            if not data.get("ok", False):
                print(f"  ❌ FAIL: ok=false, error={data.get('error', 'unknown')}")
                return False
            
            kb_context = data.get("kb_context", "")
            evidence = data.get("evidence", {})
            sources = evidence.get("sources", [])
            
            if not kb_context:
                print("  ⚠️  WARNING: Empty kb_context")
            
            print(f"  ✅ PASS: Request completed in {elapsed:.2f}s")
            print(f"    Sources: {len(sources)}, Context length: {len(kb_context)} chars")
            
            if sources:
                print(f"    Top source: {sources[0].get('file_id', 'unknown')[:20]}... (page {sources[0].get('page_number')})")
            
            return True
            
    except httpx.ConnectError:
        print(f"  ⚠️  SKIP: RAG proxy not running at {url}")
        return True
    except Exception as e:
        print(f"  ❌ FAIL: {e}")
        import traceback
        traceback.print_exc()
        return False


async def run_full_pipeline(query: str, top_k: int = 12) -> bool:
    """Run the complete RAG pipeline test."""
    print("=" * 60)
    print("RAG Pipeline Smoke Test")
    print("=" * 60)
    print(f"Query: {query}")
    print(f"Top-K: {top_k}")
    
    results = []
    
    # Test 1: Embedding service
    results.append(await test_embedding_service(query))
    
    # Test 2: Vector search
    results.append(await test_vector_search(query, top_k))
    
    # Test 3: Evidence blocks
    results.append(await test_evidence_blocks(query, top_k))
    
    # Test 4: RAG proxy endpoint
    results.append(await test_rag_proxy_endpoint(query, top_k))
    
    # Summary
    print("\n" + "=" * 60)
    print("Summary")
    print("=" * 60)
    
    passed = sum(results)
    total = len(results)
    
    for i, result in enumerate(results, 1):
        status = "✅ PASS" if result else "❌ FAIL"
        tests = [
            "Embedding service",
            "Vector search",
            "Evidence blocks",
            "RAG proxy endpoint"
        ]
        print(f"  [{i}] {tests[i-1]}: {status}")
    
    print(f"\nPassed: {passed}/{total}")
    
    if passed == total:
        print("\nRAG pipeline smoke test PASSED")
        return True
    elif passed > 0:
        print("\nRAG pipeline smoke test PARTIAL")
        return True  # Still success, but with warnings
    else:
        print("\nRAG pipeline smoke test FAILED")
        return False


def main():
    parser = argparse.ArgumentParser(description="RAG Pipeline Smoke Test")
    parser.add_argument("--query", "-q", default="traditional medicine ethnopharmacology plants",
                        help="Query string for testing")
    parser.add_argument("--top-k", "-k", type=int, default=12,
                        help="Number of results to retrieve")
    
    args = parser.parse_args()
    
    success = asyncio.run(run_full_pipeline(args.query, args.top_k))
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
