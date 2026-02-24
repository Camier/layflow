# Performance Levers (Workflow + RAG + LLM)

This document lists the runtime performance levers available in the current Layflow codebase, where they live, default values, and expected impact.

Scope: workflow execution (`backend/app/workflow/*`), unified chat/rag path (`backend/app/core/llm/chat_service.py`), and runtime settings (`backend/app/core/config.py`).

## 1) Workflow Execution Levers

### 1.1 Child-node parallelism
- Location: `backend/app/workflow/workflow_engine.py:675`
- Lever: `_execute_children(node, max_parallel=3)` uses `asyncio.Semaphore(max_parallel)` + `asyncio.gather(...)`
- Default: `max_parallel=3` (hardcoded)
- Impact: Only affects sibling nodes that can run concurrently; does not parallelize sequential chains.
- Notes:
  - Current templates are mostly sequential around expensive VLM nodes, so impact is limited unless graph shape changes.
  - This is currently code-level (not env-exposed).

### 1.2 Loop safety limits
- Location: `backend/app/workflow/components/constants.py:13`
- Lever: `LOOP_LIMITS` (`condition=1000`, `default=1000`)
- Impact: Prevents runaway loops; high limits can increase worst-case runtime substantially if conditions are mis-specified.

### 1.3 Checkpoint frequency
- Location: `backend/app/workflow/components/constants.py:20`
- Lever: `CHECKPOINT_CONFIG`
  - `interval_nodes=5`
  - `on_loop_complete=True`
  - `on_condition_gate=True`
  - `max_checkpoints=10`
- Impact: More checkpoints improve recoverability but add Redis write overhead.

### 1.4 Code node execution timeout
- Location: `backend/app/workflow/workflow_engine.py:709`
- Lever: `timeout=node.data.get("timeout", 3600)`
- Default: `3600s` per code node
- Impact: High timeouts can hide hangs and elongate failure detection.

## 2) LLM Request Behavior Levers

### 2.1 Provider timeout
- Location: `backend/app/workflow/components/llm_client.py:16,25`
- Lever: `DEFAULT_LLM_TIMEOUT_S=120` via `get_provider_timeout(...)`
- Default: `120s`
- Impact: Caps per-call wait time; lower values fail faster, higher values tolerate slow providers.

### 2.2 Retry/backoff policy
- Location: `backend/app/workflow/components/llm_client.py:29`
- Lever: `retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=60.0)`
- Default behavior: up to 4 attempts total.
- Impact: Improves resilience, but can significantly increase tail latency on unstable providers.

### 2.3 Stream vs non-stream
- Location: `backend/app/core/llm/chat_service.py:953`
- Lever: `model_config.force_non_stream`
- Default: `False` (streaming path)
- Impact:
  - Streaming usually improves responsiveness and chunk delivery.
  - Non-stream can be simpler for some provider/network stacks, but may worsen timeout sensitivity.

### 2.4 Empty-stream retry fallback
- Location: `backend/app/core/llm/chat_service.py:1162,1242`
- Lever: automatic one-time non-stream retry when stream returns empty payload.
- Impact: Increases robustness at cost of extra latency on degraded provider behavior.

## 3) Node-Level ModelConfig Levers (Template)

Template nodes carry per-node `modelConfig`, which is the highest-impact runtime control for slow workflows.

- Example location: `backend/app/workflows/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json`
- Fields:
  - `model_name`
  - `model_url`
  - `temperature`
  - `max_length`
  - `top_P`
  - `top_K`
  - `score_threshold`
  - `force_non_stream` (optional, consumed by ChatService)

### Most impactful in practice
1. `max_length` (direct token budget cap; biggest latency/cost lever)
2. `model_name` (provider/model speed profile)
3. Prompt size/shape in `prompt` and `vlmInput` (template-level)

## 4) RAG Pipeline Levers (Settings)

All in `backend/app/core/config.py`.

### 4.1 Query vector and search breadth
- `rag_max_query_vecs=48` (`:152`)
- `rag_search_limit_cap=120` (`:153`)
- `rag_candidate_images_cap=120` (`:154`)
- `rag_vector_fetch_max_workers=5` (`:155`)
- `rag_default_top_k=50` (`:290`)
- `rag_top_k_cap=120` (`:293`)
- `rag_default_score_threshold=0.0` (`:303`)

Impact: controls retrieval candidate volume and amount of downstream processing.

### 4.2 Retrieval mode strategy
- `rag_retrieval_mode="dual_then_rerank"` (`:172`)
- `rag_hybrid_enabled=False` (`:333`)

Impact: strategy choice changes CPU and Milvus load profile.

### 4.3 Evidence blocks (major prompt-size/latency contributor)
- `rag_evidence_blocks_enabled=True` (`:194`)
- `rag_evidence_blocks_top_k=24` (`:220`)
- `rag_evidence_blocks_max_file_ids=24` (`:214`)
- `rag_evidence_blocks_hydrate=True` (`:230`)
- `rag_evidence_blocks_pair_captions=True` (`:234`)
- `rag_evidence_blocks_prompt_max_items=20` (`:238`)
- `rag_evidence_blocks_prompt_max_text_chars=600` (`:244`)
- `rag_evidence_blocks_attach_images=True` (`:254`)
- `rag_evidence_blocks_max_images=6` (`:261`)
- `rag_evidence_blocks_max_image_bytes=1_800_000` (`:267`)

Impact: can heavily inflate prompt payload and model generation latency.

### 4.4 Citation integrity gate
- `rag_citation_integrity_gate_enabled=True` (`:275`)
- `rag_citation_integrity_gate_max_repairs=1` (`:282`)

Impact: enables post-generation validation and optional repair pass (quality up, latency up).

### 4.5 Candidate diversification / fallback text
- `rag_diverse_file_limit=20` (`:311`)
- `rag_diverse_pages_per_file_cap=3` (`:317`)
- `rag_fallback_text_cap=20` (`:325`)

Impact: controls breadth of context injected into prompts.

## 5) What Is Already Parallelized

- Workflow child execution: `workflow_engine.py:675` (`asyncio.gather` with semaphore)
- RAG multi-base search fan-out: `chat_service.py:356` (`asyncio.gather`)

## 6) What Is Mostly Sequential (Current Bottleneck Pattern)

- VLM-heavy nodes in the default thesis workflow run in sequence, so total latency is additive.
- Long generations on `max_length=4096` dominate wall-clock time more than Milvus/search IO.

## 7) Safe Tuning Order (Highest ROI First)

1. Reduce node `max_length` on heavy drafting nodes.
2. Use faster models on long-generation nodes; keep stronger models only where needed.
3. Reduce evidence payload (`rag_evidence_blocks_*` item/image caps, hydration, attach_images).
4. Lower `rag_max_query_vecs` and `top_K` if recall remains acceptable.
5. Tighten retry policy only if provider is stable (to cut tail latency).

## 8) Practical Profiles

### Fast Iteration Profile
- Node `max_length`: 600-1200
- `rag_evidence_blocks_attach_images=False`
- `rag_evidence_blocks_prompt_max_items`: 8-12
- `rag_evidence_blocks_top_k`: 8-12
- `rag_max_query_vecs`: 16-24

### Balanced Profile
- Node `max_length`: 1200-2200
- `rag_evidence_blocks_attach_images=True`
- `rag_evidence_blocks_prompt_max_items`: 12-16
- `rag_max_query_vecs`: 24-36

### Quality-First Profile
- Node `max_length`: 2500-4096
- Evidence blocks/image attach fully enabled
- citation integrity gate enabled

---

If you want, the next step is to create an explicit `FAST` variant of the workflow template that only changes these levers (no logic changes), so runtime and quality can be A/B measured cleanly.
