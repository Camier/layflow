"""
Core LLM services.

This module provides unified LLM services for both RAG chat and workflow operations.

Modules:
    - chat_service: Unified ChatService facade (main entry point)
    - param_normalizers: Parameter validation and normalization
    - retrieval_orchestrator: RAG embedding, search, candidate selection
    - evidence_assembler: Evidence ledger construction, image attachment
    - message_builder: History loading, content assembly
    - llm_client: OpenAI streaming/non-streaming client operations
    - citation_gate: Citation validation and repair
    - chat_persistence: DB persistence for chatflow/conversation
"""

# Main service (primary export)
from app.core.llm.chat_service import ChatService

# Infrastructure components - these will be created in future phases
# from app.core.llm.base import LLMClient, LLMClientConfig, LLMResponseChunk
# from app.core.llm.context import ChatContext, HistoryProvider

# Normalizers (for backward compatibility)
from app.core.llm.param_normalizers import (
    normalize_temperature,
    normalize_max_length,
    normalize_top_p,
    normalize_top_k,
    normalize_score_threshold,
    build_optional_openai_args,
)

# New extracted modules (optional exports for direct use)
from app.core.llm.retrieval_orchestrator import (
    RetrievalResult,
    select_retrieval_candidates,
    perform_retrieval,
    enrich_with_metadata,
)

from app.core.llm.evidence_assembler import (
    assemble_evidence_blocks,
    build_evidence_ledger,
    hydrate_evidence_ledger,
    format_evidence_for_prompt,
    extract_evidence_images,
    append_evidence_images_to_content,
)

from app.core.llm.message_builder import (
    MessageBuilder,
    load_chat_history,
    build_system_message,
    append_history_to_messages,
    build_user_message,
    should_strip_images,
    strip_images_from_messages,
    prepare_user_text,
)

from app.core.llm.llm_client import (
    LLMResponse,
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
    CitationGateProcessor,
    should_enable_citation_gate,
    is_citation_gate_active,
    validate_citations_in_text,
    repair_citations_once,
    run_citation_gate,
    format_final_text_payload,
)

from app.core.llm.chat_persistence import (
    ChatPersistence,
    get_repo_manager,
    save_chatflow_turn,
    save_conversation_turn,
    determine_status,
    build_user_chatflow_input,
)

__all__ = [
    # Main service
    "ChatService",
    # Infrastructure (placeholder for future)
    # "LLMClient",
    # "LLMClientConfig",
    # "LLMResponseChunk",
    # "ChatContext",
    # "HistoryProvider",
    # Normalizers
    "normalize_temperature",
    "normalize_max_length",
    "normalize_top_p",
    "normalize_top_k",
    "normalize_score_threshold",
    "build_optional_openai_args",
    # Retrieval orchestrator
    "RetrievalResult",
    "select_retrieval_candidates",
    "perform_retrieval",
    "enrich_with_metadata",
    # Evidence assembler
    "assemble_evidence_blocks",
    "build_evidence_ledger",
    "hydrate_evidence_ledger",
    "format_evidence_for_prompt",
    "extract_evidence_images",
    "append_evidence_images_to_content",
    # Message builder
    "MessageBuilder",
    "load_chat_history",
    "build_system_message",
    "append_history_to_messages",
    "build_user_message",
    "should_strip_images",
    "strip_images_from_messages",
    "prepare_user_text",
    # LLM client
    "LLMResponse",
    "create_openai_client",
    "is_zhipu_endpoint",
    "parse_force_non_stream",
    "build_stream_kwargs",
    "format_error_message",
    "call_llm_streaming",
    "call_llm_non_streaming",
    "process_stream_chunk",
    "process_non_stream_response",
    "close_client",
    # Citation gate
    "CitationGateProcessor",
    "should_enable_citation_gate",
    "is_citation_gate_active",
    "validate_citations_in_text",
    "repair_citations_once",
    "run_citation_gate",
    "format_final_text_payload",
    # Chat persistence
    "ChatPersistence",
    "get_repo_manager",
    "save_chatflow_turn",
    "save_conversation_turn",
    "determine_status",
    "build_user_chatflow_input",
]
