"""
Unified ChatService for both RAG-based chat and workflow LLM nodes.

This service consolidates two previously separate implementations:
- backend/app/core/llm/chat_service.py (RAG + chat path)
- backend/app/engine/llm_service.py (workflow LLM node path)

Key differences merged:
- RAG mode: Fetches model_config from database via conversation_id
- Workflow mode: Receives model_config as parameter (for node configuration)
- Workflow mode has additional parameters: history_depth, save_to_db, user_image_urls,
  supply_info, quote_variables

The implementation is split across focused modules:
- retrieval_orchestrator: RAG embedding, search, candidate selection
- evidence_assembler: Evidence ledger construction, image attachment
- message_builder: History loading, content assembly
- llm_client: OpenAI streaming/non-streaming
- citation_gate: Citation validation/repair
- chat_persistence: DB persistence for chatflow/conversation
- param_normalizers: Parameter validation and normalization
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import AsyncGenerator, Optional, Dict, Any, List, cast

from openai import AsyncOpenAI  # type: ignore[import-not-found]

from app.core.logging import logger
from app.core.config import settings
from app.core.llm.param_normalizers import (
    normalize_temperature,
    normalize_max_length,
    normalize_top_p,
    normalize_top_k,
    normalize_score_threshold,
    build_optional_openai_args,
)
from app.core.llm.retrieval_orchestrator import (
    select_retrieval_candidates,
    perform_retrieval,
    enrich_with_metadata,
    RetrievalResult,
)
from app.core.llm.evidence_assembler import assemble_evidence_blocks
from app.core.llm.message_builder import (
    load_chat_history,
    build_system_message,
    append_history_to_messages,
    build_user_message,
    should_strip_images,
    strip_images_from_messages,
    prepare_user_text,
)
from app.core.llm.llm_client import (
    create_openai_client,
    is_zhipu_endpoint,
    parse_force_non_stream,
    build_stream_kwargs,
    format_error_message,
    call_llm_streaming,
    call_llm_non_streaming,
    process_stream_chunk,
    process_non_stream_response,
    close_client,
)
from app.core.llm.citation_gate import (
    should_enable_citation_gate,
    is_citation_gate_active,
    CitationGateProcessor,
    format_final_text_payload,
)
from app.core.llm.chat_persistence import ChatPersistence
from app.retrieval.utils import replace_image_content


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

    # Expose retrieval helper for backwards compatibility
    _select_retrieval_candidates = staticmethod(select_retrieval_candidates)

    @staticmethod
    def _validate_and_normalize_param(value: Any, param_name: str, validator) -> Any:
        return validator(value)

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
        # Initialize state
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
        thinking_content: List[str] = []
        full_response: List[str] = []
        assistant_text_chunks: List[str] = []
        total_token = 0
        completion_tokens = 0
        prompt_tokens = 0
        client: Optional[AsyncOpenAI] = None
        file_used: List = []
        evidence_ledger = None

        # Citation gate configuration
        citation_gate_enabled = should_enable_citation_gate(is_workflow)
        citation_gate_active = False

        # Validate and extract model config
        model_name, model_url, api_key, base_used, system_prompt = \
            await ChatService._resolve_model_config(
                user_message_content, model_config, message_id,
                system_prompt, is_workflow
            )

        repo_manager = await ChatService._maybe_get_repo_manager(
            user_message_content, is_workflow
        )
        if not is_workflow and repo_manager:
            model_config = await repo_manager.conversation.get_conversation_model_config(
                user_message_content.conversation_id
            )

        # Normalize parameters
        assert model_config is not None  # validated in _resolve_model_config
        temperature, max_length, top_P, top_K, score_threshold = \
            ChatService._normalize_all_params(model_config, is_workflow)
        effective_score_threshold = float(score_threshold)

        # Build messages array
        messages = build_system_message(system_prompt)
        if system_prompt:
            logger.info(
                f"chat '{user_message_content.conversation_id if not is_workflow else message_id} uses system prompt'"
            )

        # Load history
        if user_message_content.parent_id:
            history_messages = await load_chat_history(
                user_message_content.conversation_id,
                user_message_content.parent_id,
                history_depth if is_workflow else 5,
                is_workflow,
            )
            append_history_to_messages(messages, history_messages)

        # Build content array
        content: List[Dict[str, Any]] = []
        bases = ChatService._collect_bases(user_message_content, base_used)
        user_images: List[Dict[str, Any]] = []
        nq_before = 0
        nq_after = 0
        distinct_files = 0
        distinct_pages = 0

        # Perform RAG retrieval if bases exist
        if bases:
            retrieval_result = await perform_retrieval(
                user_message=user_message_content.user_message,
                bases=bases,
                top_k=top_K,
                score_threshold=score_threshold,
                is_workflow=is_workflow,
            )

            t_embed_s = retrieval_result.t_embed_s
            t_search_s = retrieval_result.t_search_s
            effective_score_threshold = retrieval_result.effective_score_threshold
            distinct_files = retrieval_result.distinct_files
            distinct_pages = retrieval_result.distinct_pages
            cut_score = retrieval_result.cut_score

            # Assemble evidence blocks if enabled
            if cut_score:
                # Get query vectors for evidence assembly
                query_vecs = await ChatService._get_query_vectors(
                    user_message_content.user_message
                )
                if query_vecs:
                    nq_before = len(query_vecs)
                    from app.core.embeddings import downsample_multivector
                    query_vecs = downsample_multivector(query_vecs, settings.rag_max_query_vecs)
                    nq_after = len(query_vecs)

                evidence_ledger, evidence_block_hits, t_evidence_blocks_s = \
                    await assemble_evidence_blocks(
                        query=user_message_content.user_message,
                        query_vecs=query_vecs or [],
                        cut_score=cut_score,
                        content=content,
                    )

            # Enrich with metadata
            if cut_score:
                file_used, user_images, rag_hits, t_meta_s, _ = await enrich_with_metadata(
                    cut_score=cut_score,
                    is_workflow=is_workflow,
                    evidence_ledger_injected=evidence_ledger is not None,
                    top_k=top_K,
                    content=content,
                )

        # Build user message
        user_text = prepare_user_text(
            user_message_content.user_message, supply_info, is_workflow
        )
        user_msg = build_user_message(user_text, content)
        messages.append(user_msg)

        # Determine citation gate status
        citation_gate_active = is_citation_gate_active(citation_gate_enabled, evidence_ledger)

        # Prepare messages for model
        if should_strip_images(model_name):
            logger.info(
                "Stripping image content for text-only model compatibility | model=%s",
                model_name,
            )
            send_messages = messages
            strip_images_from_messages(send_messages)
        else:
            t_start = time.perf_counter()
            send_messages = await replace_image_content(messages)
            t_minio_s = time.perf_counter() - t_start

        # Log RAG timings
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

        # Emit file_used payload
        file_used_payload = json.dumps({
            "type": "file_used",
            "data": file_used,
            "message_id": message_id,
            "model_name": model_name,
        })

        if is_workflow:
            yield f"{file_used_payload}"
            user_images_payload = json.dumps({
                "type": "user_images",
                "data": user_images,
                "message_id": message_id,
                "model_name": model_name,
            })
            yield f"{user_images_payload}"
        else:
            yield f"data: {file_used_payload}\n\n"

        # Create OpenAI client
        try:
            client = create_openai_client(model_url, api_key)
        except Exception as e:
            logger.error(f"Error creating LLM client: {str(e)}")
            err_msg = format_error_message(e, "Configuration Error")
            payload = json.dumps({"type": "text", "data": err_msg, "message_id": message_id})
            yield f"{payload}" if is_workflow else f"data: {payload}\n\n"
            return

        # Build API arguments
        optional_args = build_optional_openai_args(
            model_name=model_name,
            temperature=temperature,
            max_length=max_length,
            top_p=top_P,
        )

        stream_kwargs = build_stream_kwargs(model_url, model_name)
        force_non_stream = parse_force_non_stream(model_config or {})

        # Initialize citation gate processor if active
        citation_processor = None
        if citation_gate_active:
            citation_processor = CitationGateProcessor(
                client=client,
                model_name=model_name,
                evidence_ledger=evidence_ledger,
                send_messages=send_messages,
                temperature=temperature,
                max_length=max_length,
                top_p=top_P,
                message_id=message_id,
                is_workflow=is_workflow,
            )

        stream_response = None
        non_stream_retry_attempted = False

        # Make API call
        try:
            if not force_non_stream:
                try:
                    stream_response = await call_llm_streaming(
                        client=client,
                        model_name=model_name,
                        messages=send_messages,
                        temperature=temperature,
                        max_length=max_length,
                        top_p=top_P,
                        stream_kwargs=stream_kwargs,
                    )
                except Exception as e:
                    logger.error(f"Error initializing chat stream: {str(e)}")
                    err_msg = format_error_message(e, "Error occurred during initialization")
                    payload = json.dumps({"type": "text", "data": err_msg, "message_id": message_id})
                    yield f"{payload}" if is_workflow else f"data: {payload}\n\n"
                    return

        except Exception as e:
            had_error = True
            logger.error(f"Error during chat setup: {str(e)}")
            err_msg = format_error_message(e, "Error occurred")
            full_response.append(err_msg)
            payload = json.dumps({"type": "text", "data": err_msg, "message_id": message_id})
            yield f"{payload}" if is_workflow else f"data: {payload}\n\n"

        # Non-stream helper
        async def _consume_non_stream_once() -> tuple[bool, List[str]]:
            nonlocal total_token, completion_tokens, prompt_tokens

            assert client is not None
            non_stream_response = await call_llm_non_streaming(
                client=client,
                model_name=model_name,
                messages=send_messages,
                temperature=temperature,
                max_length=max_length,
                top_p=top_P,
            )

            emitted, reasoning, text, total_token, completion_tokens, prompt_tokens = \
                process_non_stream_response(
                    non_stream_response, message_id, is_workflow, citation_gate_active
                )

            if reasoning:
                thinking_content.append(reasoning)
            if text:
                assistant_text_chunks.append(text)
                if not citation_gate_active:
                    full_response.append(text)

            return bool(text.strip()), emitted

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

                        # Handle reasoning
                        if hasattr(delta, "reasoning_content") and delta.reasoning_content is not None:
                            thinking_content.append(str(delta.reasoning_content))
                            if not citation_gate_active:
                                if not thinking_content or thinking_content[0] != "(isset":
                                    thinking_content.insert(0, "isset")
                                payload = json.dumps({
                                    "type": "thinking",
                                    "data": delta.reasoning_content,
                                    "message_id": message_id,
                                })
                                yield f"{payload}" if is_workflow else f"data: {payload}\n\n"

                        # Handle text
                        delta_text = delta.content if delta else None
                        if delta_text:
                            assistant_text_chunks.append(str(delta_text))
                            if not citation_gate_active:
                                if not full_response and thinking_content:
                                    if thinking_content and thinking_content[0] != "isset":
                                        thinking_content.insert(0, "isset")
                                    if thinking_content and thinking_content[-1] != "EOF":
                                        thinking_content.append("EOF")
                                    full_response.extend(thinking_content)
                                payload = json.dumps({
                                    "type": "text",
                                    "data": delta_text,
                                    "message_id": message_id,
                                })
                                full_response.append(str(delta_text))
                                yield f"{payload}" if is_workflow else f"data: {payload}\n\n"
                    else:
                        if hasattr(chunk, "usage") and chunk.usage is not None:
                            total_token = chunk.usage.total_tokens
                            completion_tokens = chunk.usage.completion_tokens
                            prompt_tokens = chunk.usage.prompt_tokens
                            payload = json.dumps({
                                "type": "token",
                                "total_token": total_token,
                                "completion_tokens": completion_tokens,
                                "prompt_tokens": prompt_tokens,
                                "message_id": message_id,
                            })
                            yield f"{payload}" if is_workflow else f"data: {payload}\n\n"

            # Handle citation gate
            if citation_gate_active and citation_processor:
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

                # Buffer and process through citation gate
                for chunk_text in assistant_text_chunks:
                    citation_processor.buffer_chunk(chunk_text)

                final_payload = await citation_processor.process_and_emit()
                yield final_payload
                full_response = citation_processor.get_final_response(
                    "".join(assistant_text_chunks)
                )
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
            full_response.append(" Abort By User")
            raise

        except Exception as e:
            had_error = True
            logger.error(f"Error during chat stream: {str(e)}")
            if not full_response and thinking_content:
                full_response.extend(thinking_content)
            err_msg = format_error_message(e, "Error occurred")
            full_response.append(err_msg)
            payload = json.dumps({"type": "text", "data": err_msg, "message_id": message_id})
            yield f"{payload}" if is_workflow else f"data: {payload}\n\n"

        finally:
            logger.info(
                f"Closing OpenAI client for conversation {user_message_content.conversation_id}"
            )
            await close_client(client)

            if not full_response:
                had_error = True
                full_response.append("No message received from AI")

            # Persist to database
            persistence = ChatPersistence(
                conversation_id=user_message_content.conversation_id,
                message_id=message_id or "",
                parent_message_id=user_message_content.parent_id,
                is_workflow=is_workflow,
                save_to_db=save_to_db if is_workflow else True,
            )

            if is_workflow and save_to_db:
                await persistence.save_turn(
                    user_message=user_msg,
                    ai_response="".join(full_response),
                    temp_db=getattr(user_message_content, "temp_db_id", "") or getattr(
                        user_message_content, "temp_db", ""
                    ),
                    file_used=file_used,
                    user_images=user_images,
                    user_image_urls=user_image_urls,
                    total_token=total_token,
                    completion_tokens=completion_tokens,
                    prompt_tokens=prompt_tokens,
                    quote_variables=quote_variables,
                )
            elif not is_workflow:
                await persistence.save_turn(
                    user_message=user_msg,
                    ai_response="".join(full_response),
                    temp_db=getattr(user_message_content, "temp_db_id", "") or getattr(
                        user_message_content, "temp_db", ""
                    ),
                    file_used=file_used,
                    user_images=user_images,
                    user_image_urls=user_image_urls,
                    total_token=total_token,
                    completion_tokens=completion_tokens,
                    prompt_tokens=prompt_tokens,
                    is_aborted=is_aborted,
                    had_error=had_error,
                )

    @staticmethod
    async def _resolve_model_config(
        user_message_content,
        model_config: Optional[Dict[str, Any]],
        message_id: Optional[str],
        system_prompt: Optional[str],
        is_workflow: bool,
    ) -> tuple[str, str, str, List[Dict[str, Any]], str]:
        """Resolve and validate model configuration."""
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
            system_prompt = system_prompt if system_prompt is not None else ""
        else:
            if not message_id:
                raise ValueError("RAG mode requires message_id parameter")

            from app.db.repositories.repository_manager import get_repository_manager
            repo_manager = await get_repository_manager()
            model_config = await repo_manager.conversation.get_conversation_model_config(
                user_message_content.conversation_id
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
        if not model_url:
            raise ValueError("Invalid model config: missing model_url")
        if not api_key:
            raise ValueError("Invalid model config: missing api_key")

        system_prompt = cast(str, system_prompt or "")
        if len(system_prompt) > 1048576:
            system_prompt = system_prompt[0:1048576]

        return model_name, model_url, api_key, base_used, system_prompt

    @staticmethod
    async def _maybe_get_repo_manager(user_message_content, is_workflow: bool):
        """Get repo manager only if needed."""
        if is_workflow:
            return None
        from app.db.repositories.repository_manager import get_repository_manager
        return await get_repository_manager()

    @staticmethod
    def _normalize_all_params(
        model_config: Dict[str, Any],
        is_workflow: bool,
    ) -> tuple[float, int, float, int, float]:
        """Normalize all model parameters."""
        if is_workflow:
            temp_raw = model_config["temperature"]
            max_len_raw = model_config["max_length"]
            top_p_raw = model_config["top_P"]
            top_k_raw = model_config["top_K"]
            score_raw = model_config["score_threshold"]
        else:
            temp_raw = model_config.get("temperature", -1)
            max_len_raw = model_config.get("max_length", -1)
            top_p_raw = model_config.get("top_P", -1)
            top_k_raw = model_config.get("top_K", -1)
            score_raw = model_config.get("score_threshold", -1)

        return (
            normalize_temperature(float(temp_raw)),
            normalize_max_length(int(max_len_raw)),
            normalize_top_p(float(top_p_raw)),
            normalize_top_k(int(top_k_raw)),
            normalize_score_threshold(float(score_raw)),
        )

    @staticmethod
    def _collect_bases(user_message_content, base_used: List) -> List[Dict[str, Any]]:
        """Collect knowledge bases for retrieval."""
        bases = []
        temp_db_id = getattr(user_message_content, "temp_db_id", "") or getattr(
            user_message_content, "temp_db", ""
        )
        if temp_db_id:
            bases.append({"baseId": temp_db_id})
        bases.extend(base_used)
        return bases

    @staticmethod
    async def _get_query_vectors(user_message: str) -> Optional[List[List[float]]]:
        """Get query embedding vectors."""
        try:
            from app.core.rag.provider_registry import get_embedding_provider
            from app.core.embeddings import normalize_multivector

            embedding_provider = get_embedding_provider()
            query_embedding = await embedding_provider.embed_dense_text([user_message])
            return normalize_multivector(query_embedding)
        except Exception as e:
            logger.warning(f"Failed to get query vectors: {e}")
            return None
