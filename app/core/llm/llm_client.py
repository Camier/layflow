"""LLM client for ChatService.

This module handles OpenAI client creation, streaming and non-streaming
API calls, and response chunk processing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Dict, List, Optional, Union, cast

from openai import AsyncOpenAI  # type: ignore[import-not-found]

from app.core.logging import logger
from app.core.llm.param_normalizers import build_optional_openai_args


@dataclass
class LLMResponse:
    """Container for LLM response data."""

    thinking_content: List[str] = field(default_factory=list)
    full_response: List[str] = field(default_factory=list)
    assistant_text_chunks: List[str] = field(default_factory=list)
    total_token: int = 0
    completion_tokens: int = 0
    prompt_tokens: int = 0
    had_error: bool = False
    is_aborted: bool = False


def create_openai_client(
    model_url: str,
    api_key: Optional[str] = None,
) -> AsyncOpenAI:
    """Create an OpenAI-compatible client.

    Args:
        model_url: Base URL for the API
        api_key: API key (optional, defaults to "unused")

    Returns:
        AsyncOpenAI client instance

    Raises:
        ValueError: If model_url is invalid
    """
    if not model_url or not str(model_url).startswith("http"):
        raise ValueError(
            f"model_url is required and must be a valid HTTP(S) URL. Got: {model_url!r}"
        )

    return AsyncOpenAI(
        api_key=api_key or "unused",
        base_url=model_url,
    )


def is_zhipu_endpoint(model_url: str, model_name: str) -> bool:
    """Check if the endpoint is a Zhipu/Z.ai API.

    Zhipu APIs don't support stream_options.

    Args:
        model_url: API base URL
        model_name: Model identifier

    Returns:
        True if this is a Zhipu endpoint
    """
    if not model_url:
        return False

    url_lower = model_url.lower()
    name_lower = model_name.lower()

    return (
        "zhipu" in url_lower
        or "bigmodel" in url_lower
        or "z.ai" in url_lower
        or ("glm" in name_lower and "open.bigmodel" in url_lower)
    )


def parse_force_non_stream(model_config: Dict[str, Any]) -> bool:
    """Parse force_non_stream setting from model config.

    Args:
        model_config: Model configuration dict

    Returns:
        Boolean indicating whether to force non-streaming
    """
    if not isinstance(model_config, dict):
        return False

    raw_force_non_stream = model_config.get("force_non_stream", False)
    if isinstance(raw_force_non_stream, bool):
        return raw_force_non_stream
    elif isinstance(raw_force_non_stream, str):
        return raw_force_non_stream.strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
    else:
        return bool(raw_force_non_stream)


def build_stream_kwargs(
    model_url: str,
    model_name: str,
) -> Dict[str, Any]:
    """Build stream kwargs for API call.

    Args:
        model_url: API base URL
        model_name: Model identifier

    Returns:
        Dict with stream options
    """
    stream_kwargs: Dict[str, Any] = {"stream": True}
    if not is_zhipu_endpoint(model_url, model_name):
        stream_kwargs["stream_options"] = {"include_usage": True}
    return stream_kwargs


def format_error_message(error: Any, context: str = "Error") -> str:
    """Format an error message for display.

    Args:
        error: Exception or error object
        context: Context string for the error

    Returns:
        Formatted error message string
    """
    return f"""**{context}:**
```LLM_Error
{str(error)}
```"""


async def call_llm_streaming(
    client: AsyncOpenAI,
    model_name: str,
    messages: List[Dict[str, Any]],
    temperature: float,
    max_length: int,
    top_p: float,
    stream_kwargs: Dict[str, Any],
) -> Any:
    """Make a streaming LLM API call.

    Args:
        client: AsyncOpenAI client
        model_name: Model identifier
        messages: Chat messages
        temperature: Temperature parameter
        max_length: Max tokens parameter
        top_p: Top-p parameter
        stream_kwargs: Additional stream options

    Returns:
        Stream response object

    Raises:
        Exception: If API call fails
    """
    optional_args = build_optional_openai_args(
        model_name=model_name,
        temperature=temperature,
        max_length=max_length,
        top_p=top_p,
    )

    return await client.chat.completions.create(
        model=model_name,
        messages=cast(Any, messages),
        **stream_kwargs,
        **optional_args,
    )


async def call_llm_non_streaming(
    client: AsyncOpenAI,
    model_name: str,
    messages: List[Dict[str, Any]],
    temperature: float,
    max_length: int,
    top_p: float,
) -> Any:
    """Make a non-streaming LLM API call.

    Args:
        client: AsyncOpenAI client
        model_name: Model identifier
        messages: Chat messages
        temperature: Temperature parameter
        max_length: Max tokens parameter
        top_p: Top-p parameter

    Returns:
        Response object

    Raises:
        Exception: If API call fails
    """
    optional_args = build_optional_openai_args(
        model_name=model_name,
        temperature=temperature,
        max_length=max_length,
        top_p=top_p,
    )

    return await client.chat.completions.create(
        model=model_name,
        messages=cast(Any, messages),
        stream=False,
        **optional_args,
    )


def process_stream_chunk(
    chunk: Any,
    message_id: Optional[str],
    is_workflow: bool,
    citation_gate_active: bool,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Process a single stream chunk.

    Args:
        chunk: Stream chunk from API
        message_id: Message ID for payload
        is_workflow: Whether this is workflow mode
        citation_gate_active: Whether citation gate is active

    Returns:
        Tuple of (thinking_payload, text_payload, token_payload) - any may be None
    """
    thinking_payload = None
    text_payload = None
    token_payload = None

    if chunk.choices:
        delta = chunk.choices[0].delta

        # Handle reasoning content (thinking)
        if (
            hasattr(delta, "reasoning_content")
            and delta.reasoning_content is not None
        ):
            if not citation_gate_active:
                payload = json.dumps(
                    {
                        "type": "thinking",
                        "data": delta.reasoning_content,
                        "message_id": message_id,
                    }
                )
                thinking_payload = payload if is_workflow else f"data: {payload}\n\n"

        # Handle text content
        delta_text = delta.content if delta else None
        if delta_text:
            if not citation_gate_active:
                payload = json.dumps(
                    {
                        "type": "text",
                        "data": delta_text,
                        "message_id": message_id,
                    }
                )
                text_payload = payload if is_workflow else f"data: {payload}\n\n"
    else:
        # Handle usage info
        if hasattr(chunk, "usage") and chunk.usage is not None:
            payload = json.dumps(
                {
                    "type": "token",
                    "total_token": chunk.usage.total_tokens,
                    "completion_tokens": chunk.usage.completion_tokens,
                    "prompt_tokens": chunk.usage.prompt_tokens,
                    "message_id": message_id,
                }
            )
            token_payload = payload if is_workflow else f"data: {payload}\n\n"

    return thinking_payload, text_payload, token_payload


def process_non_stream_response(
    response: Any,
    message_id: Optional[str],
    is_workflow: bool,
    citation_gate_active: bool,
) -> tuple[List[str], str, str, int, int, int]:
    """Process a non-streaming response.

    Args:
        response: Non-stream response from API
        message_id: Message ID for payload
        is_workflow: Whether this is workflow mode
        citation_gate_active: Whether citation gate is active

    Returns:
        Tuple of (emitted_chunks, reasoning_text, text_content, total_tokens, completion_tokens, prompt_tokens)
    """
    emitted_chunks: List[str] = []

    choices = getattr(response, "choices", None) or []
    first_choice = choices[0] if choices else None
    message_obj = (
        getattr(first_choice, "message", None)
        if first_choice is not None
        else None
    )

    reasoning_text = str(getattr(message_obj, "reasoning_content", "") or "")
    text_content = str(getattr(message_obj, "content", "") or "")

    total_tokens = 0
    completion_tokens = 0
    prompt_tokens = 0

    # Emit reasoning if present and gate not active
    if reasoning_text and not citation_gate_active:
        payload = json.dumps(
            {
                "type": "thinking",
                "data": reasoning_text,
                "message_id": message_id,
            }
        )
        emitted_chunks.append(payload if is_workflow else f"data: {payload}\n\n")

    # Emit text content if present and gate not active
    if text_content and not citation_gate_active:
        payload = json.dumps(
            {
                "type": "text",
                "data": text_content,
                "message_id": message_id,
            }
        )
        emitted_chunks.append(payload if is_workflow else f"data: {payload}\n\n")

    # Extract usage
    usage = getattr(response, "usage", None)
    if usage is not None:
        total_tokens = int(getattr(usage, "total_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)

        payload = json.dumps(
            {
                "type": "token",
                "total_token": total_tokens,
                "completion_tokens": completion_tokens,
                "prompt_tokens": prompt_tokens,
                "message_id": message_id,
            }
        )
        emitted_chunks.append(payload if is_workflow else f"data: {payload}\n\n")

    return emitted_chunks, reasoning_text, text_content, total_tokens, completion_tokens, prompt_tokens


async def close_client(client: Optional[AsyncOpenAI]) -> None:
    """Close an OpenAI client.

    Args:
        client: Client to close (may be None)
    """
    if client:
        try:
            await client.close()
        except Exception as close_error:
            logger.debug(f"Failed to close OpenAI client cleanly: {close_error}")
