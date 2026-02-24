"""Parameter normalizers for LLM and RAG configuration.

These functions validate and normalize configuration parameters to ensure
they fall within acceptable ranges. Sentinel value -1 means "use provider default"
and is preserved for handling by the LLM client.
"""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.core.rag.retrieval_params import normalize_top_k as normalize_rag_top_k


def normalize_temperature(temperature: float) -> float:
    """Normalize temperature parameter.

    Args:
        temperature: Temperature value, -1 for provider default.

    Returns:
        Normalized temperature in [0, 2], or -1 for default.
    """
    if temperature < 0 and not temperature == -1:
        return 0
    elif temperature > 2:
        return 2
    return temperature


def normalize_max_length(max_length: int) -> int:
    """Normalize max_length (max_tokens) parameter.

    Args:
        max_length: Maximum tokens, -1 for provider default.

    Returns:
        Normalized max_length in [1024, 1048576], or -1 for default.
    """
    if max_length < 1024 and not max_length == -1:
        return 1024
    elif max_length > 1048576:
        return 1048576
    return max_length


def normalize_top_p(top_p: float) -> float:
    """Normalize top_p parameter.

    Args:
        top_p: Top-p sampling value, -1 for provider default.

    Returns:
        Normalized top_p in [0, 1], or -1 for default.
    """
    if top_p < 0 and not top_p == -1:
        return 0
    elif top_p > 1:
        return 1
    return top_p


def normalize_top_k(top_k: int) -> int:
    """Normalize RAG top_k parameter.

    This uses settings for caps and defaults, and delegates to
    retrieval_params.normalize_top_k for the actual calculation.

    Args:
        top_k: Number of results to retrieve.

    Returns:
        Normalized top_k within configured bounds.
    """
    top_k_cap = int(getattr(settings, "rag_top_k_cap", 120))
    default_top_k = int(getattr(settings, "rag_default_top_k", 50))
    sparse_min_k = int(getattr(settings, "rag_search_limit_min", 50))

    retrieval_mode = getattr(settings, "rag_retrieval_mode", "dense")
    if retrieval_mode == "dense" and getattr(settings, "rag_hybrid_enabled", False):
        retrieval_mode = "hybrid"

    return normalize_rag_top_k(
        top_k,
        retrieval_mode=retrieval_mode,
        default_top_k=default_top_k,
        top_k_cap=top_k_cap,
        sparse_min_k=sparse_min_k,
    )


def normalize_score_threshold(score_threshold: float) -> float:
    """Normalize score threshold parameter.

    Args:
        score_threshold: Score threshold, -1 for default.

    Returns:
        Normalized score threshold in [0, 20], or configured default for -1.
    """
    if score_threshold == -1:
        return float(getattr(settings, "rag_default_score_threshold", 0.0))
    elif score_threshold < 0:
        return 0
    elif score_threshold > 20:
        return 20
    return score_threshold


def build_optional_openai_args(
    *,
    model_name: str,
    temperature: float,
    max_length: int,
    top_p: float,
) -> dict[str, Any]:
    """Build optional arguments dict for OpenAI API calls.

    Only includes parameters that are not set to the sentinel value -1.
    When -1 is passed, the parameter is omitted and the provider uses its default.

    Args:
        model_name: Model identifier (currently unused, for logging/debugging).
        temperature: Normalized temperature (-1 to omit).
        max_length: Normalized max tokens (-1 to omit).
        top_p: Normalized top_p (-1 to omit).

    Returns:
        Dict with only non-sentinel parameters.
    """
    optional_args: dict[str, Any] = {}

    if temperature != -1:
        optional_args["temperature"] = temperature
    if max_length != -1:
        optional_args["max_tokens"] = max_length
    if top_p != -1:
        optional_args["top_p"] = top_p

    return optional_args
