# VLM Node RAG Wiring Guide

This document describes how to connect workflow VLM nodes to layflow's native ChatService RAG retrieval using the `base_used` mechanism.

## Overview

The layflow ChatService (`backend/app/core/llm/chat_service.py`) supports RAG retrieval triggered by the `base_used` field in a VLM node's `modelConfig`. When `base_used` contains one or more `baseId` values, the ChatService automatically:

1. Embeds the user query using ColQwen2.5 (via model_server)
2. Searches the configured Milvus collections for relevant patches/pages
3. Optionally runs MaxSim reranking for citation-grade retrieval
4. Injects retrieved evidence into the LLM prompt

## Current Workflow VLM Nodes

| Node ID | Node Name | Type | Current `base_used` | RAG Recommendation |
|---------|-----------|------|---------------------|-------------------|
| `n1` | Requirements | vlm | `[]` | **NO** - Structural output only |
| `n1_fix` | Fix Requirements | vlm | `[]` | **NO** - Error correction only |
| `n1_rag_plan` | Topic RAG Plan | vlm | `[]` | **NO** - Query planning (no evidence needed) |
| `n2` | Nuance Map | vlm | `[]` | **YES** - Needs evidence for debates/perspectives |
| `n2_fix` | Fix Nuance Map | vlm | `[]` | **NO** - Error correction only |
| `n3` | Macro Outline | vlm | `[]` | **MAYBE** - Could use evidence for chapter planning |
| `n4_rag_plan` | Chapter RAG Plan | vlm | `[]` | **NO** - Query planning only |
| `n4_micro` | Micro Outline | vlm | `[]` | **YES** - Needs evidence for subsections |
| `n5_qc` | QC (Nuanced Plan) | vlm | `[]` | **NO** - Validation only |
| `n7_display` | Display | vlm | `[]` | **NO** - Output rendering only |

### RAG Status Rationale

**Nodes that SHOULD have RAG enabled:**

1. **`n2` (Nuance Map)**: This node produces core_concepts, competing_perspectives, key_debates, methodological_options, and boundary_conditions. These require evidence from the corpus to avoid hallucination and produce grounded academic content.

2. **`n4_micro` (Micro Outline)**: This node expands chapters into sections/subsections with citations. It explicitly asks for `citations` and `evidence_plan` fields per subsection, making RAG retrieval essential.

**Nodes that COULD have RAG (optional):**

1. **`n3` (Macro Outline)**: While not strictly required, RAG could help suggest relevant sources per chapter. However, the current architecture uses a separate RAG retrieval step (`n1_rag_fetch`) that provides `evidence_topic` context, so native RAG may be redundant here.

**Nodes that should NOT have RAG:**

- **Structural nodes** (`n1`, `n1_fix`, `n2_fix`): These produce/fix JSON schemas without evidence needs
- **Planning nodes** (`n1_rag_plan`, `n4_rag_plan`): These generate retrieval queries, not evidence-based content
- **Validation nodes** (`n5_qc`): These validate existing content structure
- **Display nodes** (`n7_display`): These render final output

## Native RAG vs. Current Code-Node RAG

### Current Architecture (Code-Node RAG)

The workflow currently uses code nodes (`n1_rag_fetch`, `n4_rag_fetch`) that call an external HTTP endpoint:

```
n1_rag_plan --> n1_rag_fetch (HTTP POST to rag_endpoint_url) --> n2
n4_rag_plan --> n4_rag_fetch (HTTP POST to rag_endpoint_url) --> n4_micro
```

**Limitations:**
- Requires running a separate RAG service
- Uses external HTTP call with serialization overhead
- Context is passed as `kb_context_topic`/`kb_context_chapter` strings
- No native Evidence Ledger / citation integrity integration

### Native RAG Architecture (Recommended)

Using `base_used` in VLM modelConfig triggers native ChatService RAG:

```
n2 (with base_used) --> ChatService RAG --> Milvus + Evidence Ledger
n4_micro (with base_used) --> ChatService RAG --> Milvus + Evidence Ledger
```

**Benefits:**
- Direct Milvus access via provider registry (no HTTP hop)
- Native Evidence Ledger injection with `[E##]` anchors
- Citation integrity gate validation (configurable)
- ColPali patch-level retrieval with MaxSim reranking
- Evidence image attachment (figures, tables, etc.)

## Configuration

### 1. Environment Variables

Add to your `.env` file:

```bash
# Enable external-stores mode
RAG_VECTOR_SEARCH_PROVIDER="milvus_colpali_patch_maxsim"
RAG_METADATA_PROVIDER="layflow_data_dir"
RAG_ASSET_PROVIDER="filesystem"

# Milvus connection
MILVUS_URI="http://127.0.0.1:19530"

# Data sources
EXTERNAL_DATA_ROOT="backend/data"
MODEL_SERVER_URL="http://127.0.0.1:8005"

# Evidence blocks (citation-grade retrieval)
RAG_EVIDENCE_BLOCKS_ENABLED=true
RAG_EVIDENCE_BLOCKS_COLLECTION="colpali_kanna_128_evidence_blocks_el"
RAG_EVIDENCE_BLOCKS_DATALAB_ROOT="/LAB/@thesis/layflow/datalab_extraction"

# Citation integrity gate (workflow mode)
RAG_CITATION_INTEGRITY_GATE_ENABLED=true
RAG_CITATION_INTEGRITY_GATE_MAX_REPAIRS=1

# BaseId to Milvus collection mapping
RAG_BASE_ID_MAP_JSON='{"thesis_corpus": "colpali_kanna_128"}'
```

### 2. RAG_BASE_ID_MAP_JSON Format

The `RAG_BASE_ID_MAP_JSON` maps workflow `baseId` values to Milvus collections:

**Simple string mapping:**
```json
{
  "thesis_corpus": "colpali_kanna_128",
  "secondary_corpus": "colpali_other_128"
}
```

**Object mapping (with additional options):**
```json
{
  "thesis_corpus": {
    "milvus_patch_collection": "colpali_kanna_128"
  }
}
```

### 3. VLM Node modelConfig with base_used

For each RAG-enabled VLM node, update the `modelConfig`:

#### Node n2 (Nuance Map)

```json
{
  "modelConfig": {
    "model_id": "thesis_deepseek_reasoner",
    "model_name": "ollama-cloud/deepseek-v3.2",
    "model_url": "http://127.0.0.1:4000/v1",
    "api_key": "",
    "base_used": [
      {"baseId": "thesis_corpus"}
    ],
    "system_prompt": "You are an expert academic supervisor. Be rigorous, cautious, and structured. Use the provided Evidence Ledger citations [E##] to ground your claims.",
    "temperature": 0.2,
    "max_length": 8192,
    "top_P": 1,
    "top_K": 50,
    "score_threshold": 0.0
  }
}
```

#### Node n4_micro (Micro Outline)

```json
{
  "modelConfig": {
    "model_id": "thesis_deepseek_reasoner",
    "model_name": "ollama-cloud/deepseek-v3.2",
    "model_url": "http://127.0.0.1:4000/v1",
    "api_key": "",
    "base_used": [
      {"baseId": "thesis_corpus"}
    ],
    "system_prompt": "You are an expert academic supervisor. Be rigorous, cautious, and structured. Use the provided Evidence Ledger citations [E##] in the citations field of each subsection.",
    "temperature": 0.2,
    "max_length": 8192,
    "top_P": 1,
    "top_K": 50,
    "score_threshold": 0.0
  }
}
```

### 4. Recommended Parameter Adjustments

When enabling RAG, consider these adjustments:

| Parameter | Non-RAG Value | RAG-Enabled Value | Reason |
|-----------|--------------|-------------------|--------|
| `max_length` | 4096 | 8192 | RAG context takes tokens |
| `top_K` | 10 | 50 | More candidates for evidence |
| `score_threshold` | -1 | 0.0 | Accept all retrieved evidence |

### 5. System Prompt Enhancement

RAG-enabled nodes should include guidance on using the Evidence Ledger:

```
You are an expert academic supervisor. Be rigorous, cautious, and structured.

EVIDENCE GUIDELINES:
- Use the provided Evidence Ledger citations [E##] to ground your claims
- Each [E##] anchor references a specific source in the corpus
- When making factual claims, prefer evidence-backed statements
- If uncertain, acknowledge limitations rather than speculating
```

## Migration Path

### Phase 1: Add Native RAG to n2 and n4_micro

1. Update environment variables with `RAG_BASE_ID_MAP_JSON`
2. Modify `n2` and `n4_micro` modelConfig to include `base_used`
3. Test with a simple thesis topic to verify evidence retrieval

### Phase 2: Remove Redundant Code Nodes (Optional)

Once native RAG is verified:

1. Remove `n1_rag_plan` and `n1_rag_fetch` (topic-level RAG now via n2)
2. Remove `n4_rag_plan` and `n4_rag_fetch` (chapter-level RAG now via n4_micro)
3. Update edges to connect directly

### Simplified Workflow After Migration

```
n0 --> n1 --> n1_val --> n1_gate --> n2 (with base_used) --> n2_val --> n2_gate
                                                            |
                                                            v
                                                          n3 --> n3_init --> n4_loop
                                                                                    |
                                                                                    v
                                                                          n4_micro (with base_used)
                                                                                    |
                                                                                    v
                                                                                n5_qc --> ...
```

## Verification Checklist

After wiring VLM nodes with native RAG:

- [ ] Milvus is running and accessible at `MILVUS_URI`
- [ ] Collection `colpali_kanna_128` exists and contains data
- [ ] Model server is running at `MODEL_SERVER_URL`
- [ ] `RAG_BASE_ID_MAP_JSON` is set in environment
- [ ] VLM nodes have `base_used` configured
- [ ] ChatService logs show RAG retrieval timing (`RAG timings ...`)
- [ ] Evidence Ledger appears in LLM context (check logs for `Evidence Ledger` text)
- [ ] LLM output contains `[E##]` citation anchors

## Troubleshooting

### No RAG Retrieval Occurring

1. Check `base_used` is not empty: `base_used: [{"baseId": "thesis_corpus"}]`
2. Verify `RAG_BASE_ID_MAP_JSON` maps the baseId to a valid collection
3. Ensure `MILVUS_URI` is reachable and the collection exists

### Collection Not Found

```
Milvus external provider: unmapped base_id=xxx
```

Solution: Add the baseId to `RAG_BASE_ID_MAP_JSON` or ensure the collection exists.

### Evidence Ledger Not Injected

1. Verify `RAG_EVIDENCE_BLOCKS_ENABLED=true`
2. Check `RAG_EVIDENCE_BLOCKS_COLLECTION` points to a valid collection
3. Ensure `RAG_EVIDENCE_BLOCKS_DATALAB_ROOT` contains valid extraction data

### Citation Integrity Gate Failures

If the gate removes citations:

1. Check the Evidence Ledger contains items with valid `evidence_id` values
2. Ensure LLM output uses only `[E##]` anchors that exist in the ledger
3. Increase `RAG_CITATION_INTEGRITY_GATE_MAX_REPAIRS` if needed

## Related Files

| File | Purpose |
|------|---------|
| `backend/app/core/llm/chat_service.py` | Unified ChatService with RAG integration |
| `backend/app/core/rag/providers_external_milvus.py` | External Milvus provider with baseId resolution |
| `backend/app/core/rag/provider_registry.py` | Provider factory functions |
| `backend/app/core/config.py` | Settings including `rag_base_id_map_json` |
| `backend/app/retrieval/evidence_ledger.py` | Evidence Ledger formatting |
| `backend/app/retrieval/citation_integrity.py` | Citation validation |
