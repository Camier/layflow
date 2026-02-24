"""
Core LLM services.

This module provides unified LLM services for both RAG chat and workflow operations.

Modules:
    - chat_service: Unified ChatService facade
    - param_normalizers: Parameter validation and normalization
    - base: Low-level LLM client infrastructure
    - context: Chat context and history management
"""

# Main service (primary export)
from app.core.llm.chat_service import ChatService

# Infrastructure components
from app.core.llm.base import LLMClient, LLMClientConfig, LLMResponseChunk
from app.core.llm.context import ChatContext, HistoryProvider

# Normalizers (for backward compatibility)
from app.core.llm.param_normalizers import (
    normalize_temperature,
    normalize_max_length,
    normalize_top_p,
    normalize_top_k,
    normalize_score_threshold,
    build_optional_openai_args,
)

__all__ = [
    # Main service
    "ChatService",
    # Infrastructure
    "LLMClient",
    "LLMClientConfig",
    "LLMResponseChunk",
    "ChatContext",
    "HistoryProvider",
    # Normalizers
    "normalize_temperature",
    "normalize_max_length",
    "normalize_top_p",
    "normalize_top_k",
    "normalize_score_threshold",
    "build_optional_openai_args",
]
