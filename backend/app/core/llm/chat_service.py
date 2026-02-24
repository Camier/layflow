"""
Unified ChatService for both RAG-based chat and workflow LLM nodes.

This service consolidates two previously separate implementations:
- backend/app/rag/llm_service.py (417 lines) - Used for /api/v1/chat endpoints
- backend/app/workflow/llm_service.py (415 lines) - Used for workflow LLM nodes

Key differences merged:
- RAG mode: Fetches model_config from database via conversation_id
- Workflow mode: Receives model_config as parameter (for node configuration)
- Workflow mode has additional parameters: history_depth, save_to_db, user_image_urls,
  supply_info, quote_variables

Common utilities are shared via app.core.embeddings (normalize_multivector).
"""

import asyncio
import json
import time
from pathlib import Path
from typing import AsyncGenerator, Optional, Dict, Any, List, cast
from openai import AsyncOpenAI  # type: ignore[import-not-found]

from app.core.logging import logger
from app.core.rag.provider_registry import (
    get_embedding_provider,
    get_evidence_blocks_provider,
    get_metadata_provider,
    get_vector_search_provider,
)
from app.core.rag.providers import VectorSearchHit
from app.core.rag.rag_pipeline import maybe_cache_get, maybe_cache_set, maybe_rerank
from app.core.llm.param_normalizers import (
    normalize_temperature,
    normalize_max_length,
    normalize_top_p,
    normalize_top_k,
    normalize_score_threshold,
    build_optional_openai_args,
)
from app.retrieval.utils import replace_image_content, sort_and_filter
from app.retrieval.message import find_depth_parent_mesage
from app.core.config import settings
from app.core.embeddings import normalize_multivector, downsample_multivector
from app.common.thesis_urls import build_thesis_page_image_url, build_thesis_pdf_url


class ChatService:
    """
    Unified LLM chat service supporting both RAG and workflow modes.

    The service automatically detects the mode based on parameters:
    - RAG mode: model_config is None, fetched from DB via conversation_id
    - Workflow mode: model_config is provided as parameter
    """

    # Expose normalizers as static methods for backwards compatibility
    _normalize_temperature = staticmethod(normalize_temperature)
    _normalize_max_length = staticmethod(normalize_max_length)
    _normalize_top_p = staticmethod(normalize_top_p)
    _normalize_top_k = staticmethod(normalize_top_k)
    _normalize_score_threshold = staticmethod(normalize_score_threshold)
    _build_optional_openai_args = staticmethod(build_optional_openai_args)

    @staticmethod
    def _validate_and_normalize_param(value: Any, param_name: str, validator) -> Any:
        return validator(value)

    @staticmethod
    def _select_retrieval_candidates(
        result_score: list[dict[str, Any]],
        *,
        top_k: int,
        score_threshold: float,
    ) -> tuple[list[dict[str, Any]], float, bool]:
        sorted_score = sort_and_filter(result_score, min_score=score_threshold)
        effective_threshold = float(score_threshold)
        threshold_relaxed = False

        if not sorted_score and result_score and score_threshold > 0:
            relaxed_threshold = float(
                getattr(settings, "rag_default_score_threshold", 0.0)
            )
            relaxed_score = sort_and_filter(result_score, min_score=relaxed_threshold)
            if relaxed_score:
                sorted_score = relaxed_score
                effective_threshold = relaxed_threshold
                threshold_relaxed = True

        if not sorted_score and result_score:
            sorted_score = sort_and_filter(result_score, min_score=None)
            if sorted_score:
                effective_threshold = float("-inf")
                threshold_relaxed = True

        cut_score = sorted_score[:top_k]
        return cut_score, effective_threshold, threshold_relaxed

    @staticmethod
    async def create_chat_stream(
        user_message_content,
        model_config: Optional[Dict[str, Any]] = None,
        message_id: Optional[str] = None,
        system_prompt: Optional[str] = None,
        history_depth: int = 5,
        save_to_db: bool = False,
        user_image_urls: Optional[List] = None,
        supply_info: str = "",
        quote_variables: Optional[Dict] = None,
        is_workflow: bool = False,
    ) -> AsyncGenerator[str, None]:
        """
        Create chat stream with unified RAG and workflow support.

        Args:
            user_message_content: User message object (different types for RAG vs workflow)
            model_config: Optional model config dict (workflow mode). If None, fetched from DB.
            message_id: Message ID for tracking
            system_prompt: Optional system prompt override (workflow mode)
            history_depth: How many parent messages to include (workflow mode)
            save_to_db: Whether to save to database (workflow mode)
            user_image_urls: User-provided image URLs (workflow mode)
            supply_info: Additional context from MCP/tools (workflow mode)
            quote_variables: Template variable replacement dict (workflow mode)
            is_workflow: True if called from workflow, False for RAG chat

        Yields:
            str: SSE-formatted JSON chunks with type markers (text, thinking, file_used, token)
        """
        # Standalone isolation:
        # Only connect to MongoDB when the specific code path needs it (RAG mode,
        # saving chat turns, or optional metadata lookups). This allows workflow
        # execution without requiring the full Layra backend stack.
        repo_manager = None

        user_image_urls = user_image_urls or []
        quote_variables = quote_variables or {}

        t0 = time.perf_counter()
        t_embed_s = 0.0
        t_search_s = 0.0
        t_meta_s = 0.0
        t_minio_s = 0.0
        t_evidence_blocks_s = 0.0
        rag_hits = 0
        evidence_block_hits = 0

        is_aborted = False
        had_error = False
        thinking_content = []
        full_response = []
        assistant_text_chunks: list[str] = []
        total_token = 0
        completion_tokens = 0
        prompt_tokens = 0
        client: AsyncOpenAI | None = None
        file_used: list = []
        evidence_ledger = None

        citation_gate_enabled = bool(
            getattr(settings, "rag_citation_integrity_gate_enabled", False)
        ) and bool(is_workflow)
        citation_gate_active = False

        if is_workflow:
            if not model_config:
                raise ValueError("Workflow mode requires model_config parameter")
            if not message_id:
                raise ValueError("Workflow mode requires message_id parameter")

            required_keys = ["model_name", "model_url", "api_key", "base_used"]
            missing_keys = [k for k in required_keys if k not in model_config]
            if missing_keys:
                raise ValueError(
                    f"Workflow model_config missing required keys: {missing_keys}"
                )

            model_name = model_config["model_name"]
            model_url = model_config["model_url"]
            api_key = model_config["api_key"]
            base_used = model_config["base_used"]

            if system_prompt is None:
                system_prompt = ""
        else:
            if not message_id:
                raise ValueError("RAG mode requires message_id parameter")

            # Lazy import: workflow-only / external-stores runs should not require Mongo/Motor at import time.
            from app.db.repositories.repository_manager import get_repository_manager

            repo_manager = await get_repository_manager()
            model_config = (
                await repo_manager.conversation.get_conversation_model_config(
                    user_message_content.conversation_id
                )
            )
            if not model_config:
                raise ValueError(
                    "Conversation not found or model config missing. "
                    "Create the conversation and configure its model settings first."
                )

            model_name = model_config.get("model_name")
            model_url = model_config.get("model_url")
            api_key = model_config.get("api_key")
            base_used = model_config.get("base_used") or []
            system_prompt = model_config.get("system_prompt") or ""

        if not model_name:
            raise ValueError("Invalid model config: missing model_name")

        system_prompt = cast(str, system_prompt or "")

        if len(system_prompt) > 1048576:
            system_prompt = system_prompt[0:1048576]

        # Normalize parameters
        if is_workflow:
            temp_raw = model_config["temperature"]
            max_len_raw = model_config["max_length"]
            top_p_raw = model_config["top_P"]
        else:
            temp_raw = model_config.get("temperature", -1)
            max_len_raw = model_config.get("max_length", -1)
            top_p_raw = model_config.get("top_P", -1)

        temperature = ChatService._normalize_temperature(float(temp_raw))
        max_length = ChatService._normalize_max_length(int(max_len_raw))
        top_P = ChatService._normalize_top_p(float(top_p_raw))
        top_K = ChatService._normalize_top_k(
            model_config.get("top_K", -1) if not is_workflow else model_config["top_K"]
        )
        score_threshold = ChatService._normalize_score_threshold(
            model_config.get("score_threshold", -1)
            if not is_workflow
            else model_config["score_threshold"]
        )
        effective_score_threshold = float(score_threshold)

        # Build messages array
        if not system_prompt:
            messages = []
        else:
            messages = [
                {
                    "role": "system",
                    "content": [{"type": "text", "text": system_prompt}],
                }
            ]
            logger.info(
                f"chat '{user_message_content.conversation_id if not is_workflow else message_id} uses system prompt'"
            )

        # Handle history based on mode
        if is_workflow and user_message_content.parent_id:
            logger.info(
                f"{user_message_content.conversation_id} chatflow memory enabled, fetching parent nodes..."
            )
            history_messages = await find_depth_parent_mesage(
                user_message_content.conversation_id,
                user_message_content.parent_id,
                MAX_PARENT_DEPTH=history_depth,
                chatflow=True,
            )
            for i in range(len(history_messages), 0, -1):
                messages.append(history_messages[i - 1])
        elif not is_workflow:
            history_messages = await find_depth_parent_mesage(
                user_message_content.conversation_id,
                user_message_content.parent_id,
                MAX_PARENT_DEPTH=5,
            )
            for i in range(len(history_messages), 0, -1):
                messages.append(history_messages[i - 1])

        # Process user uploaded files and RAG retrieval
        content = []
        bases = []
        user_images = []
        nq_before = 0
        nq_after = 0
        distinct_files = 0
        distinct_pages = 0

        temp_db_id = getattr(user_message_content, "temp_db_id", "") or getattr(
            user_message_content, "temp_db", ""
        )
        if temp_db_id:
            bases.append({"baseId": temp_db_id})

        bases.extend(base_used)

        if bases:
            result_score = []

            try:
                embedding_provider = get_embedding_provider()
                vector_search_provider = get_vector_search_provider()
                metadata_provider = get_metadata_provider()

                query_vecs = []
                try:
                    t_start = time.perf_counter()
                    query_embedding = await embedding_provider.embed_dense_text(
                        [user_message_content.user_message]
                    )
                    query_vecs = normalize_multivector(query_embedding)
                    nq_before = len(query_vecs)
                    query_vecs = downsample_multivector(
                        query_vecs, settings.rag_max_query_vecs
                    )
                    nq_after = len(query_vecs)
                    t_embed_s += time.perf_counter() - t_start
                except Exception as e:
                    logger.warning(f"RAG retrieval skipped (embedding failed): {e}")

                retrieval_mode = getattr(settings, "rag_retrieval_mode", "dense")
                if retrieval_mode == "dense" and getattr(
                    settings, "rag_hybrid_enabled", False
                ):
                    retrieval_mode = "hybrid"

                sparse_vecs = []
                sparse_query = None
                if query_vecs and retrieval_mode in [
                    "hybrid",
                    "sparse_then_rerank",
                    "dual_then_rerank",
                ]:
                    try:
                        sparse_result = await embedding_provider.embed_sparse_text(
                            [user_message_content.user_message]
                        )
                        if sparse_result and len(sparse_result) > 0:
                            sparse_query = sparse_result[0]
                            if retrieval_mode == "hybrid":
                                sparse_vecs = [sparse_query] * len(query_vecs)
                    except Exception as e:
                        logger.warning(
                            f"Sparse embedding failed, falling back to dense-only: {e}"
                        )

                # --- RAG cache check (opt-in, no-op when RAG_CACHE_ENABLED=false) ---
                _query_text = user_message_content.user_message
                try:
                    from app.db.redis import redis as _redis_mgr

                    _rag_redis = await _redis_mgr.get_redis_connection()
                except Exception:
                    _rag_redis = None
                _cached_hits = await maybe_cache_get(
                    _query_text, _rag_redis, embedding_provider
                )
                if _cached_hits is not None:
                    result_score = _cached_hits
                    logger.debug("chat_service: RAG cache hit, skipping vector search")

                if query_vecs and _cached_hits is None:
                    if (
                        retrieval_mode in ["sparse_then_rerank", "dual_then_rerank"]
                        and sparse_query
                    ):
                        search_data = {
                            "mode": retrieval_mode,
                            "dense_vecs": query_vecs,
                            "sparse_query": sparse_query,
                        }
                    elif sparse_vecs:
                        search_data = {
                            "dense_vecs": query_vecs,
                            "sparse_vecs": sparse_vecs,
                        }
                    else:
                        search_data = query_vecs

                    async def _search_single_base(base: dict) -> list:
                        """Search a single KB, returning scores with base_id attached."""
                        base_id = str(base.get("baseId") or "")
                        if not base_id:
                            return []
                        try:
                            if is_workflow:
                                if not await vector_search_provider.base_exists(
                                    base_id
                                ):
                                    return []
                            scores = await vector_search_provider.search(
                                base_id=base_id, data=search_data, top_k=top_K
                            )
                            for score in scores:
                                score.setdefault("base_id", base_id)
                            return scores
                        except Exception as e:
                            if is_workflow:
                                logger.debug(f"Base {base_id} search failed: {e}")
                            else:
                                logger.debug(
                                    f"Base {base_id} not accessible or empty: {e}"
                                )
                            return []

                    t_search_start = time.perf_counter()
                    results_list = await asyncio.gather(
                        *[_search_single_base(base) for base in bases],
                        return_exceptions=True,
                    )
                    for result in results_list:
                        if isinstance(result, list):
                            result_score.extend(result)
                    t_search_s = time.perf_counter() - t_search_start

                    cut_score, effective_score_threshold, threshold_relaxed = (
                        ChatService._select_retrieval_candidates(
                            result_score,
                            top_k=top_K,
                            score_threshold=score_threshold,
                        )
                    )
                    if threshold_relaxed:
                        logger.warning(
                            "RAG fallback: relaxed score_threshold from %.3f to %.3f due to zero candidates",
                            float(score_threshold),
                            float(effective_score_threshold),
                        )
                    distinct_files = len(
                        {
                            str(s.get("file_id"))
                            for s in cut_score
                            if s.get("file_id") is not None
                        }
                    )
                    distinct_pages = len(
                        {
                            (str(file_id), int(page_num))
                            for s in cut_score
                            if (file_id := s.get("file_id")) is not None
                            and (page_num := s.get("page_number")) is not None
                        }
                    )

                    if not cut_score and retrieval_mode in [
                        "hybrid",
                        "sparse_then_rerank",
                        "dual_then_rerank",
                    ]:
                        dense_fallback_scores: list[dict[str, Any]] = []

                        async def _search_single_base_dense(base: dict) -> list:
                            base_id = str(base.get("baseId") or "")
                            if not base_id:
                                return []
                            try:
                                if is_workflow:
                                    if not await vector_search_provider.base_exists(
                                        base_id
                                    ):
                                        return []
                                scores = await vector_search_provider.search(
                                    base_id=base_id,
                                    data=query_vecs,
                                    top_k=top_K,
                                )
                                for score in scores:
                                    score.setdefault("base_id", base_id)
                                return scores
                            except Exception:
                                return []

                        t_dense_fallback_start = time.perf_counter()
                        dense_results_list = await asyncio.gather(
                            *[_search_single_base_dense(base) for base in bases],
                            return_exceptions=True,
                        )
                        for result in dense_results_list:
                            if isinstance(result, list):
                                dense_fallback_scores.extend(result)
                        t_search_s += time.perf_counter() - t_dense_fallback_start

                        if dense_fallback_scores:
                            cut_score, effective_score_threshold, threshold_relaxed = (
                                ChatService._select_retrieval_candidates(
                                    dense_fallback_scores,
                                    top_k=top_K,
                                    score_threshold=score_threshold,
                                )
                            )
                            if cut_score:
                                logger.warning(
                                    "RAG fallback: switched to dense-only retrieval after zero candidates in mode=%s",
                                    retrieval_mode,
                                )
                                if threshold_relaxed:
                                    logger.warning(
                                        "RAG fallback: relaxed score_threshold from %.3f to %.3f during dense fallback",
                                        float(score_threshold),
                                        float(effective_score_threshold),
                                    )
                                distinct_files = len(
                                    {
                                        str(file_id)
                                        for s in cut_score
                                        if (file_id := s.get("file_id")) is not None
                                    }
                                )
                                distinct_pages = len(
                                    {
                                        (str(file_id), int(page_num))
                                        for s in cut_score
                                        if (file_id := s.get("file_id")) is not None
                                        and (page_num := s.get("page_number")) is not None
                                    }
                                )

                    if cut_score:
                        # --- Optional reranking (opt-in, no-op when RAG_RERANK_ENABLED=false) ---
                        cut_score = await maybe_rerank(
                            _query_text, cut_score, top_k=top_K
                        )

                        # --- Cache store (opt-in, no-op when RAG_CACHE_ENABLED=false) ---
                        if _cached_hits is None:
                            await maybe_cache_set(
                                _query_text, cut_score, _rag_redis, embedding_provider
                            )

                        # Optional: second-stage MAX_SIM block retrieval for citation-grade grounding.
                        #
                        # This is safe-by-default: we only run it when we have a candidate shortlist
                        # from the first-stage retriever (cut_score).
                        evidence_ledger_injected = False
                        if (
                            bool(
                                getattr(settings, "rag_evidence_blocks_enabled", False)
                            )
                            and query_vecs
                            and user_message_content.user_message
                        ):
                            try:
                                prefilter_level = (
                                    str(
                                        getattr(
                                            settings,
                                            "rag_evidence_blocks_prefilter_level",
                                            "doc",
                                        )
                                    )
                                    .strip()
                                    .lower()
                                )
                                max_file_ids = int(
                                    getattr(
                                        settings, "rag_evidence_blocks_max_file_ids", 24
                                    )
                                )
                                top_k_blocks = int(
                                    getattr(settings, "rag_evidence_blocks_top_k", 24)
                                )

                                # Candidate set (dedupe, keep order).
                                cand_file_ids: list[str] = []
                                cand_pages: list[tuple[str, int]] = []
                                seen_f: set[str] = set()
                                seen_p: set[tuple[str, int]] = set()
                                for s in cut_score:
                                    fid = str(s.get("file_id") or "").strip()
                                    pn = s.get("page_number")
                                    if not fid:
                                        continue
                                    try:
                                        pn_i = int(pn) if pn is not None else 0
                                    except Exception:
                                        pn_i = 0

                                    if prefilter_level == "page" and pn_i > 0:
                                        if fid not in seen_f:
                                            seen_f.add(fid)
                                            cand_file_ids.append(fid)
                                        key = (fid, pn_i)
                                        if key not in seen_p:
                                            seen_p.add(key)
                                            cand_pages.append(key)
                                    else:
                                        if fid not in seen_f:
                                            seen_f.add(fid)
                                            cand_file_ids.append(fid)
                                    if len(cand_file_ids) >= max_file_ids:
                                        break

                                # Provider enforces "no global MAX_SIM" by requiring candidates.
                                if cand_file_ids or cand_pages:
                                    t_ev = time.perf_counter()
                                    evidence_provider = get_evidence_blocks_provider()
                                    hits = await evidence_provider.search(
                                        query=str(user_message_content.user_message),
                                        dense_vecs=query_vecs,
                                        candidate_file_ids=cand_file_ids,
                                        candidate_pages=cand_pages
                                        if prefilter_level == "page"
                                        else None,
                                        top_k=top_k_blocks,
                                    )
                                    t_evidence_blocks_s += time.perf_counter() - t_ev

                                    if hits:
                                        from app.retrieval.bibliography import (
                                            attach_bibliography_from_datalab_root,
                                            format_bibliography_for_prompt,
                                        )
                                        from app.retrieval.evidence_assets import (
                                            extract_evidence_images_from_datalab,
                                        )
                                        from app.retrieval.evidence_ledger import (
                                            format_ledger_for_prompt,
                                            hydrate_ledger_from_datalab_root,
                                            ledger_from_milvus_hits,
                                            pair_figures_with_nearest_captions_from_datalab_root,
                                            pair_tables_with_nearest_captions_from_datalab_root,
                                        )

                                        datalab_root = Path(
                                            getattr(
                                                settings,
                                                "rag_evidence_blocks_datalab_root",
                                                "datalab_extraction",
                                            )
                                        )
                                        ledger = ledger_from_milvus_hits(
                                            query=str(
                                                user_message_content.user_message
                                            ),
                                            hits=cast("list[dict[str, Any]]", hits),
                                            max_items=max(50, int(top_k_blocks)),
                                        )
                                        # Keep ledger object for citation integrity validation in workflow mode.
                                        evidence_ledger = ledger
                                        if bool(
                                            getattr(
                                                settings,
                                                "rag_evidence_blocks_hydrate",
                                                True,
                                            )
                                        ):
                                            hydrate_ledger_from_datalab_root(
                                                ledger,
                                                datalab_root=datalab_root,
                                                max_text_chars=int(
                                                    getattr(
                                                        settings,
                                                        "rag_evidence_blocks_prompt_max_text_chars",
                                                        600,
                                                    )
                                                )
                                                * 4,
                                                max_html_chars=4000,
                                            )
                                        if bool(
                                            getattr(
                                                settings,
                                                "rag_evidence_blocks_pair_captions",
                                                True,
                                            )
                                        ):
                                            pair_figures_with_nearest_captions_from_datalab_root(
                                                ledger, datalab_root=datalab_root
                                            )
                                            pair_tables_with_nearest_captions_from_datalab_root(
                                                ledger, datalab_root=datalab_root
                                            )

                                        citation_style = (
                                            str(
                                                getattr(
                                                    settings,
                                                    "rag_evidence_blocks_citation_style",
                                                    "apa",
                                                )
                                            )
                                            .strip()
                                            .lower()
                                        )
                                        attach_bibliography_from_datalab_root(
                                            ledger,
                                            datalab_root=datalab_root,
                                            style=citation_style,
                                        )
                                        ledger_text = format_ledger_for_prompt(
                                            ledger,
                                            max_items=int(
                                                getattr(
                                                    settings,
                                                    "rag_evidence_blocks_prompt_max_items",
                                                    20,
                                                )
                                            ),
                                            max_text_chars=int(
                                                getattr(
                                                    settings,
                                                    "rag_evidence_blocks_prompt_max_text_chars",
                                                    600,
                                                )
                                            ),
                                        )
                                        bib_text = format_bibliography_for_prompt(
                                            ledger,
                                            style=citation_style,
                                            max_sources=12,
                                        )
                                        injected = ledger_text + (
                                            "\n" + bib_text if bib_text else ""
                                        )
                                        content.append(
                                            {"type": "text", "text": injected}
                                        )

                                        # Optional: attach evidence images (figures/pictures/tables) to the prompt.
                                        #
                                        # We inline as base64 data URLs to avoid dependence on MinIO and to ensure
                                        # VLMs can "see" the actual blocks referenced by [E##].
                                        if bool(
                                            getattr(
                                                settings,
                                                "rag_evidence_blocks_attach_images",
                                                True,
                                            )
                                        ):
                                            try:
                                                imgs = extract_evidence_images_from_datalab(
                                                    ledger,
                                                    datalab_root=datalab_root,
                                                    max_images=int(
                                                        getattr(
                                                            settings,
                                                            "rag_evidence_blocks_max_images",
                                                            6,
                                                        )
                                                    ),
                                                    max_image_bytes=int(
                                                        getattr(
                                                            settings,
                                                            "rag_evidence_blocks_max_image_bytes",
                                                            1_800_000,
                                                        )
                                                    ),
                                                )
                                                if imgs:
                                                    content.append(
                                                        {
                                                            "type": "text",
                                                            "text": "EVIDENCE_IMAGES (use with the Evidence Ledger ids):",
                                                        }
                                                    )
                                                    for im in imgs:
                                                        label = f"[{im.evidence_id}] {im.block_type} image"
                                                        if im.caption_hint:
                                                            label += f" | hint: {im.caption_hint}"
                                                        content.append(
                                                            {
                                                                "type": "text",
                                                                "text": label,
                                                            }
                                                        )
                                                        content.append(
                                                            {
                                                                "type": "image_url",
                                                                "image_url": {
                                                                    "url": im.data_url
                                                                },
                                                            }
                                                        )
                                            except Exception:
                                                logger.debug(
                                                    "Non-critical evidence image attachment failed",
                                                    exc_info=True,
                                                )

                                        evidence_ledger_injected = True
                                        evidence_block_hits += len(hits)
                            except Exception:
                                logger.debug(
                                    "Non-critical evidence-blocks retrieval failed",
                                    exc_info=True,
                                )

                        t_start = time.perf_counter()
                        try:
                            preview_refs: list[tuple[str, str, int]] = []
                            seen: set[tuple[str, int]] = set()
                            for s in cut_score:
                                base_id = str(s.get("base_id") or "")
                                fid = s.get("file_id")
                                pn = s.get("page_number")
                                if not base_id or fid is None or pn is None:
                                    continue
                                try:
                                    pn_i = int(pn)
                                except Exception:
                                    logger.debug(
                                        f"Failed to parse page_number={pn} for file_id={fid} in chat_service",
                                        exc_info=True,
                                    )
                                    continue
                                key = (str(fid), pn_i)
                                if key in seen:
                                    continue
                                seen.add(key)
                                preview_refs.append((base_id, str(fid), pn_i))

                            previews_by_pair = (
                                await metadata_provider.get_page_previews(preview_refs)
                            )
                        except Exception:
                            logger.debug("Failed to fetch page previews", exc_info=True)
                            previews_by_pair = {}

                        file_infos = await metadata_provider.get_hit_asset_info(
                            cut_score  # type: ignore[arg-type]
                        )
                        t_meta_s += time.perf_counter() - t_start

                        fallback_text_used = 0
                        fallback_text_cap = min(
                            int(getattr(settings, "rag_fallback_text_cap", 20)),
                            int(top_K)
                            if top_K and top_K > 0
                            else int(getattr(settings, "rag_fallback_text_cap", 20)),
                        )
                        if evidence_ledger_injected:
                            # Avoid prompt bloat: the ledger already includes compact, citeable snippets.
                            fallback_text_cap = 0

                        for score, file_and_image_info in zip(cut_score, file_infos):
                            if file_and_image_info.get("status") != "success":
                                logger.warning(
                                    "RAG hit skipped (metadata mismatch): "
                                    f"base_id={score.get('base_id')} "
                                    f"file_id={score.get('file_id')} "
                                    f"image_id={score.get('image_id')} "
                                    f"page_number={score.get('page_number')}"
                                )

                                try:
                                    fid = str(score.get("file_id") or "")
                                    pn = int(score.get("page_number") or 0)
                                    if fid and pn > 0:
                                        preview = previews_by_pair.get((fid, pn)) or ""
                                        filename = score.get("filename") or fid

                                        api_base = settings.api_version_url
                                        thesis_pdf_url = build_thesis_pdf_url(
                                            api_base, file_id=fid
                                        )
                                        thesis_image_url = build_thesis_page_image_url(
                                            api_base,
                                            file_id=fid,
                                            page_number=pn,
                                            dpi=150,
                                        )

                                        base_id = str(score.get("base_id") or "")
                                        file_used.append(
                                            {
                                                "score": score.get("score", 0.0),
                                                "knowledge_db_id": base_id or "thesis",
                                                "file_name": filename,
                                                "file_id": fid,
                                                "page_number": pn,
                                                "image_id": score.get("image_id"),
                                                "text_preview": preview[:1200]
                                                if preview
                                                else "",
                                                "image_url": thesis_image_url,
                                                "file_url": thesis_pdf_url,
                                            }
                                        )
                                        rag_hits += 1

                                        if (
                                            preview
                                            and fallback_text_used < fallback_text_cap
                                        ):
                                            injected = preview[:1200]
                                            content.append(
                                                {
                                                    "type": "text",
                                                    "text": (
                                                        f"[RAG Source] {filename} (page {pn})\n"
                                                        f"{injected}"
                                                    ),
                                                }
                                            )
                                            fallback_text_used += 1
                                except Exception:
                                    logger.debug(
                                        "Non-critical fallback text extraction failed",
                                        exc_info=True,
                                    )
                                continue

                            fid = str(score.get("file_id") or "")
                            pn = int(score.get("page_number") or 0)
                            preview = ""
                            try:
                                preview = previews_by_pair.get((fid, pn)) or ""
                            except Exception:
                                logger.warning(
                                    "Failed to extract preview from score metadata",
                                    exc_info=True,
                                )

                            file_used.append(
                                {
                                    "score": score["score"],
                                    "knowledge_db_id": file_and_image_info.get(
                                        "knowledge_db_id"
                                    )
                                    or str(score.get("base_id") or ""),
                                    "file_name": file_and_image_info.get("file_name")
                                    or score.get("filename")
                                    or fid,
                                    "file_id": score.get("file_id"),
                                    "page_number": score.get("page_number"),
                                    "image_id": score.get("image_id"),
                                    "text_preview": preview[:1200] if preview else "",
                                    "image_url": file_and_image_info.get(
                                        "image_url", ""
                                    ),
                                    "file_url": file_and_image_info.get("file_url", ""),
                                }
                            )
                            content.append(
                                {
                                    "type": "image_url",
                                    "image_url": file_and_image_info.get("image_ref"),
                                }
                            )
                            user_images.append(
                                {
                                    "type": "image_url",
                                    "image_url": file_and_image_info.get("image_ref"),
                                }
                            )
                            rag_hits += 1
            except Exception as e:
                logger.error(
                    f"Critical error in RAG retrieval block: {e}", exc_info=True
                )

        # Build user message content
        user_text = user_message_content.user_message
        if is_workflow and supply_info:
            user_text += supply_info

        content.append({"type": "text", "text": user_text})
        user_message = {"role": "user", "content": content}
        messages.append(user_message)

        # Citation integrity gate is only meaningful when we have a ledger injected.
        # We activate it in workflow mode to avoid concatenating "draft + repaired" outputs.
        citation_gate_active = bool(
            citation_gate_enabled and evidence_ledger is not None
        )

        # Some OpenAI-compatible endpoints are text-only even when the workflow is "VLM"-shaped.
        # In these cases we strip images and rely on text previews / injected context.
        #
        # This is intentionally conservative: we only strip for known text-only families.
        def _should_strip_images(m: str) -> bool:
            m = (m or "").lower().strip()
            return (
                "deepseek"
                in m  # DeepSeek OpenAI-compatible endpoints are text-only in this stack
                or m.startswith(
                    "ollama-"
                )  # LiteLLM's ollama-* models are typically text-only
                or m.startswith("ollama/")  # defensive: some configs use ollama/<name>
            )

        if _should_strip_images(model_name):
            logger.info(
                "Stripping image content for text-only model compatibility | model=%s",
                model_name,
            )
            send_messages = messages
            for msg in send_messages:
                if isinstance(msg.get("content"), list):
                    msg["content"] = [
                        item
                        for item in msg["content"]
                        if not (
                            isinstance(item, dict) and item.get("type") == "image_url"
                        )
                    ]
        else:
            t_start = time.perf_counter()
            send_messages = await replace_image_content(messages)
            t_minio_s += time.perf_counter() - t_start

        if bases:
            logger.info(
                "RAG timings "
                f"embed_s={t_embed_s:.3f} "
                f"search_s={t_search_s:.3f} "
                f"meta_s={t_meta_s:.3f} "
                f"minio_s={t_minio_s:.3f} "
                f"evidence_blocks_s={t_evidence_blocks_s:.3f} "
                f"nq_before={nq_before} "
                f"nq_after={nq_after} "
                f"hits={rag_hits} "
                f"evidence_block_hits={evidence_block_hits} "
                f"top_K={top_K} "
                f"score_threshold={score_threshold} "
                f"score_threshold_effective={effective_score_threshold if bases else score_threshold} "
                f"retrieval_mode={getattr(settings, 'rag_retrieval_mode', 'dense')} "
                f"distinct_files={distinct_files} "
                f"distinct_pages={distinct_pages} "
                f"total_s={(time.perf_counter() - t0):.3f} "
                f"mode={'workflow' if is_workflow else 'rag'}"
            )

        # Emit retrieval evidence early (before client init).
        file_used_payload = json.dumps(
            {
                "type": "file_used",
                "data": file_used,
                "message_id": message_id,
                "model_name": model_name,
            }
        )

        if is_workflow:
            yield f"{file_used_payload}"

            user_images_payload = json.dumps(
                {
                    "type": "user_images",
                    "data": user_images,
                    "message_id": message_id,
                    "model_name": model_name,
                }
            )
            yield f"{user_images_payload}"
        else:
            yield f"data: {file_used_payload}\n\n"

        # Create OpenAI-compatible client — user must provide model_url
        try:
            if not model_url or not str(model_url).startswith("http"):
                raise ValueError(
                    f"model_url is required and must be a valid HTTP(S) URL. Got: {model_url!r}"
                )
            client = AsyncOpenAI(
                api_key=api_key or "unused",
                base_url=model_url,
            )
        except Exception as e:
            logger.error(f"Error creating LLM client: {str(e)}")
            err_msg = f"""⚠️ **Configuration Error**:
```LLM_Error
{str(e)}
```"""
            payload = json.dumps(
                {"type": "text", "data": err_msg, "message_id": message_id}
            )
            if is_workflow:
                yield f"{payload}"
            else:
                yield f"data: {payload}\n\n"
            return

        optional_args = ChatService._build_optional_openai_args(
            model_name=model_name,
            temperature=temperature,
            max_length=max_length,
            top_p=top_P,
        )

        # Zhipu/Z.ai APIs don't support stream_options — detect from model_url
        is_zhipu = False
        if model_url:
            url_lower = model_url.lower()
            name_lower = model_name.lower()
            is_zhipu = (
                "zhipu" in url_lower
                or "bigmodel" in url_lower
                or "z.ai" in url_lower
                or ("glm" in name_lower and "open.bigmodel" in url_lower)
            )

        stream_kwargs: Dict[str, Any] = {"stream": True}
        if not is_zhipu:
            stream_kwargs["stream_options"] = {"include_usage": True}

        force_non_stream = False
        if isinstance(model_config, dict):
            raw_force_non_stream = model_config.get("force_non_stream", False)
            if isinstance(raw_force_non_stream, bool):
                force_non_stream = raw_force_non_stream
            elif isinstance(raw_force_non_stream, str):
                force_non_stream = raw_force_non_stream.strip().lower() in {
                    "1",
                    "true",
                    "yes",
                    "on",
                }
            else:
                force_non_stream = bool(raw_force_non_stream)

        stream_response = None
        if not force_non_stream:
            # Call API with streaming
            try:
                stream_response = await client.chat.completions.create(
                    model=model_name,
                    messages=cast(Any, send_messages),  # type: ignore[arg-type]
                    **stream_kwargs,
                    **optional_args,
                )
            except Exception as e:
                logger.error(f"Error initializing chat stream: {str(e)}")
                err_msg = f"""⚠️ **Error occurred during initialization**:
```LLM_Error
{str(e)}
```"""
                payload = json.dumps(
                    {"type": "text", "data": err_msg, "message_id": message_id}
                )
                if is_workflow:
                    yield f"{payload}"
                else:
                    yield f"data: {payload}\n\n"
                return

        async def _consume_non_stream_once() -> tuple[bool, list[str]]:
            nonlocal total_token, completion_tokens, prompt_tokens

            emitted_chunks: list[str] = []
            assert client is not None
            non_stream_response = await client.chat.completions.create(
                model=model_name,
                messages=cast(Any, send_messages),  # type: ignore[arg-type]
                stream=False,
                **optional_args,
            )

            choices = getattr(non_stream_response, "choices", None) or []
            first_choice = choices[0] if choices else None
            message_obj = (
                getattr(first_choice, "message", None)
                if first_choice is not None
                else None
            )

            reasoning_text = str(getattr(message_obj, "reasoning_content", "") or "")
            if reasoning_text:
                thinking_content.append(reasoning_text)
                if not citation_gate_active:
                    if not thinking_content or thinking_content[0] != "<think>":
                        thinking_content.insert(0, "<think>")
                    payload = json.dumps(
                        {
                            "type": "thinking",
                            "data": reasoning_text,
                            "message_id": message_id,
                        }
                    )
                    emitted_chunks.append(
                        payload if is_workflow else f"data: {payload}\n\n"
                    )

            text_content = str(getattr(message_obj, "content", "") or "")
            if text_content:
                assistant_text_chunks.append(text_content)
                if not citation_gate_active:
                    if not full_response and thinking_content:
                        if thinking_content and thinking_content[0] != "<think>":
                            thinking_content.insert(0, "<think>")
                        if thinking_content and thinking_content[-1] != "</think>":
                            thinking_content.append("</think>")
                        full_response.extend(thinking_content)
                    payload = json.dumps(
                        {
                            "type": "text",
                            "data": text_content,
                            "message_id": message_id,
                        }
                    )
                    full_response.append(text_content)
                    emitted_chunks.append(
                        payload if is_workflow else f"data: {payload}\n\n"
                    )

            usage = getattr(non_stream_response, "usage", None)
            if usage is not None:
                total_token = int(getattr(usage, "total_tokens", 0) or 0)
                completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                payload = json.dumps(
                    {
                        "type": "token",
                        "total_token": total_token,
                        "completion_tokens": completion_tokens,
                        "prompt_tokens": prompt_tokens,
                        "message_id": message_id,
                    }
                )
                emitted_chunks.append(
                    payload if is_workflow else f"data: {payload}\n\n"
                )

            return bool(text_content.strip()), emitted_chunks

        non_stream_retry_attempted = False

        # Process response
        try:
            if force_non_stream:
                has_text, emitted = await _consume_non_stream_once()
                for payload in emitted:
                    yield payload
                if not has_text:
                    raise RuntimeError("No message received from AI")
            else:
                assert stream_response is not None
                async for chunk in stream_response:
                    if chunk.choices:
                        delta = chunk.choices[0].delta

                        if (
                            hasattr(delta, "reasoning_content")
                            and delta.reasoning_content is not None
                        ):
                            # Buffer reasoning for possible logging, but do not include in gated output.
                            thinking_content.append(str(delta.reasoning_content))
                            if not citation_gate_active:
                                if (
                                    not thinking_content
                                    or thinking_content[0] != "<think>"
                                ):
                                    thinking_content.insert(0, "<think>")
                                payload = json.dumps(
                                    {
                                        "type": "thinking",
                                        "data": delta.reasoning_content,
                                        "message_id": message_id,
                                    }
                                )
                                if is_workflow:
                                    yield f"{payload}"
                                else:
                                    yield f"data: {payload}\n\n"

                        delta_text = delta.content if delta else None
                        if delta_text:
                            assistant_text_chunks.append(str(delta_text))
                            if not citation_gate_active:
                                if not full_response and thinking_content:
                                    # Preserve legacy behavior: embed thinking into stored output once
                                    # the visible content starts, for clients that only consume text.
                                    if (
                                        thinking_content
                                        and thinking_content[0] != "<think>"
                                    ):
                                        thinking_content.insert(0, "<think>")
                                    if (
                                        thinking_content
                                        and thinking_content[-1] != "</think>"
                                    ):
                                        thinking_content.append("</think>")
                                    full_response.extend(thinking_content)
                                payload = json.dumps(
                                    {
                                        "type": "text",
                                        "data": delta_text,
                                        "message_id": message_id,
                                    }
                                )
                                full_response.append(str(delta_text))
                                if is_workflow:
                                    yield f"{payload}"
                                else:
                                    yield f"data: {payload}\n\n"
                    else:
                        if hasattr(chunk, "usage") and chunk.usage is not None:
                            total_token = chunk.usage.total_tokens
                            completion_tokens = chunk.usage.completion_tokens
                            prompt_tokens = chunk.usage.prompt_tokens
                            payload = json.dumps(
                                {
                                    "type": "token",
                                    "total_token": total_token,
                                    "completion_tokens": completion_tokens,
                                    "prompt_tokens": prompt_tokens,
                                    "message_id": message_id,
                                }
                            )
                            if is_workflow:
                                yield f"{payload}"
                            else:
                                yield f"data: {payload}\n\n"

            if citation_gate_active:
                if not assistant_text_chunks:
                    if not force_non_stream and not non_stream_retry_attempted:
                        non_stream_retry_attempted = True
                        logger.warning(
                            "Streaming returned no text, retrying once with non-stream call | "
                            f"conversation={user_message_content.conversation_id}"
                        )
                        has_text, emitted = await _consume_non_stream_once()
                        for payload in emitted:
                            yield payload
                        if not has_text:
                            raise RuntimeError("No message received from AI")
                    else:
                        raise RuntimeError("No message received from AI")

                from app.retrieval.citation_integrity import validate_citations

                draft_text = "".join(assistant_text_chunks)

                async def _repair_once(text: str, unknown_ids: list[str]) -> str:
                    assert client is not None
                    allowed_ids = [
                        it.evidence_id
                        for it in (evidence_ledger.items if evidence_ledger else [])
                    ]
                    allowed = ", ".join(allowed_ids[:60])
                    repair_prompt = (
                        "Rewrite the assistant DRAFT below into a final, citation-grade academic answer.\n"
                        "Constraints:\n"
                        f"- You may ONLY cite evidence ids that exist in the Evidence Ledger: {allowed}\n"
                        "- Do NOT invent new evidence ids.\n"
                        "- If a claim cannot be supported by the provided evidence, remove it or mark it as uncertain.\n"
                        "- Keep the structure (sections, tables/formulas) if present, but fix citations.\n"
                        f"- Unknown ids detected in DRAFT: {unknown_ids}\n\n"
                        "Return ONLY the rewritten answer text (no JSON, no meta commentary).\n\n"
                        "DRAFT:\n"
                        f"{text}"
                    )
                    repair_messages = list(send_messages) + [
                        {"role": "user", "content": repair_prompt}
                    ]
                    repaired = await client.chat.completions.create(
                        model=model_name,
                        messages=cast(Any, repair_messages),  # type: ignore[arg-type]
                        stream=False,
                        **optional_args,
                    )
                    try:
                        msg = repaired.choices[0].message
                        return str(getattr(msg, "content", "") or "")
                    except Exception:
                        return str(getattr(repaired, "choices", "") or "")

                max_repairs = int(
                    getattr(settings, "rag_citation_integrity_gate_max_repairs", 1)
                )
                final_text = draft_text
                for _attempt in range(max(0, max_repairs)):
                    report = validate_citations(text=final_text, ledger=evidence_ledger)  # type: ignore[arg-type]
                    if report.ok:
                        break
                    final_text = await _repair_once(final_text, report.unknown_ids)

                # Final hard guarantee: strip any remaining unknown ids rather than emitting fabricated anchors.
                report2 = validate_citations(text=final_text, ledger=evidence_ledger)  # type: ignore[arg-type]
                if not report2.ok:
                    for uid in report2.unknown_ids:
                        final_text = final_text.replace(f"[{uid}]", "")

                # Emit only the final validated text to workflow consumers.
                payload = json.dumps(
                    {"type": "text", "data": final_text, "message_id": message_id}
                )
                if is_workflow:
                    yield f"{payload}"
                else:
                    yield f"data: {payload}\n\n"

                full_response = [final_text]
            else:
                if not full_response:
                    if not force_non_stream and not non_stream_retry_attempted:
                        non_stream_retry_attempted = True
                        logger.warning(
                            "Streaming returned empty payload, retrying once with non-stream call | "
                            f"conversation={user_message_content.conversation_id}"
                        )
                        has_text, emitted = await _consume_non_stream_once()
                        for payload in emitted:
                            yield payload
                        if not has_text:
                            raise RuntimeError("No message received from AI")
                    else:
                        raise RuntimeError("No message received from AI")

        except asyncio.CancelledError:
            logger.info("Request was cancelled by client")
            is_aborted = True
            if not full_response and thinking_content:
                full_response.extend(thinking_content)
            full_response.append(" ⚠️ Abort By User")
            raise

        except Exception as e:
            had_error = True
            logger.error(f"Error during chat stream: {str(e)}")
            if not full_response and thinking_content:
                full_response.extend(thinking_content)
            err_msg = f"""⚠️ **Error occurred**:
 ```LLM_Error
{str(e)}
 ```"""
            full_response.append(err_msg)

            payload = json.dumps(
                {"type": "text", "data": err_msg, "message_id": message_id}
            )
            if is_workflow:
                yield f"{payload}"
            else:
                yield f"data: {payload}\n\n"

        finally:
            logger.info(
                f"Closing OpenAI client for conversation {user_message_content.conversation_id}"
            )
            if client:
                try:
                    await client.close()
                except Exception as close_error:
                    logger.debug(
                        f"Failed to close OpenAI client cleanly: {close_error}"
                    )

            if not full_response:
                had_error = True
                full_response.append(
                    """⚠️ **Error occurred**:
 ```LLM_Error
 No message received from AI
 ```"""
                )

            if is_workflow and save_to_db:
                if repo_manager is None:
                    from app.db.repositories.repository_manager import (
                        get_repository_manager,
                    )

                    repo_manager = await get_repository_manager()
                from app.engine.utils import replace_template

                ai_response = "".join(full_response)
                if quote_variables:
                    ai_response = replace_template(ai_response, quote_variables)
                ai_message = {"role": "assistant", "content": ai_response}

                if not user_image_urls:
                    user_image_urls = user_images

                user_chatflow_input = {"role": "user", "content": user_image_urls}

                logger.info(
                    f"chatflow {user_message_content.conversation_id} saving to mongodb..."
                )
                await repo_manager.chatflow.chatflow_add_turn(
                    chatflow_id=user_message_content.conversation_id,
                    message_id=message_id,
                    parent_message_id=user_message_content.parent_id,
                    user_message=cast(Any, user_chatflow_input),
                    temp_db=user_message_content.temp_db_id,
                    ai_message=cast(Any, ai_message),
                    file_used=file_used,
                    status="",
                    total_token=total_token,
                    completion_tokens=completion_tokens,
                    prompt_tokens=prompt_tokens,
                )
            elif not is_workflow:
                if repo_manager is None:
                    from app.db.repositories.repository_manager import (
                        get_repository_manager,
                    )

                    repo_manager = await get_repository_manager()
                ai_message = {"role": "assistant", "content": "".join(full_response)}
                try:
                    await repo_manager.conversation.add_turn(
                        conversation_id=user_message_content.conversation_id,
                        message_id=message_id,
                        parent_message_id=user_message_content.parent_id,
                        user_message=cast(Any, user_message),
                        temp_db=user_message_content.temp_db_id,
                        ai_message=cast(Any, ai_message),
                        file_used=file_used,
                        status=(
                            "aborted"
                            if is_aborted
                            else ("failed" if had_error else "completed")
                        ),
                        total_token=total_token,
                        completion_tokens=completion_tokens,
                        prompt_tokens=prompt_tokens,
                    )
                except Exception as db_error:
                    logger.error(
                        f"Failed to persist chat turn for conversation {user_message_content.conversation_id}: {db_error}"
                    )
                logger.info(
                    f"Save conversation {user_message_content.conversation_id} to mongodb"
                )
