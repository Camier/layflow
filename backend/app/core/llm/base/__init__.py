"""Base infrastructure for LLM services.

This module provides low-level LLM client infrastructure:

Classes:
    LLMClient: AsyncOpenAI wrapper with streaming support
        - from_model_config(): Factory method from config dict
        - stream_completion(): Async generator of chunks
        - complete(): Non-streaming completion
        - should_strip_images(): Check if model requires image stripping

    LLMClientConfig: Configuration dataclass
        - model_name, model_url, api_key
        - temperature, max_tokens, top_p

    LLMResponseChunk: Standardized streaming response
        - type: "text" | "thinking" | "token" | "error"
        - data: Content string
        - Token usage metrics

Usage:
    from app.core.llm.base import LLMClient, LLMClientConfig

    config = LLMClientConfig(
        model_name="gpt-4",
        model_url="https://api.openai.com/v1",
        api_key="sk-...",
    )
    client = LLMClient(config)
    await client.create()

    async for chunk in client.stream_completion(messages):
        print(chunk.data)
"""

from .llm_client import LLMClient, LLMClientConfig, LLMResponseChunk

__all__ = ["LLMClient", "LLMClientConfig", "LLMResponseChunk"]
