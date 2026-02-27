"""Low-level LLM client wrapper with streaming support.

Responsibilities:
- AsyncOpenAI client creation and lifecycle
- Streaming vs non-streaming API calls
- Provider-specific adaptations (Zhipu, etc.)
- Token usage tracking
- Error formatting
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, AsyncGenerator, Dict, List, Optional

from openai import AsyncOpenAI  # type: ignore[import-not-found]

from app.core.logging import logger


@dataclass
class LLMResponseChunk:
    """Standardized chunk from LLM streaming."""

    type: str  # "text", "thinking", "token", "error"
    data: Optional[str] = None
    message_id: Optional[str] = None
    total_token: int = 0
    completion_tokens: int = 0
    prompt_tokens: int = 0


@dataclass
class LLMClientConfig:
    """Configuration for LLM client."""

    model_name: str
    model_url: str
    api_key: str
    temperature: float = -1
    max_tokens: int = -1
    top_p: float = -1
    force_non_stream: bool = False


class LLMClient:
    """
    Low-level LLM client with streaming support.

    Single responsibility: Manage OpenAI-compatible API calls.
    """

    # Models that don't support images
    TEXT_ONLY_MODELS = frozenset(
        {
            "deepseek-chat",
            "deepseek-coder",
            "gpt-4-turbo-preview",
        }
    )

    def __init__(self, config: LLMClientConfig) -> None:
        self._config = config
        self._client: Optional[AsyncOpenAI] = None
        self._is_zhipu: bool = False

    @classmethod
    def from_model_config(cls, model_config: Dict[str, Any]) -> "LLMClient":
        """Create client from model configuration dict."""
        config = LLMClientConfig(
            model_name=model_config.get("model_name", ""),
            model_url=model_config.get("model_url", ""),
            api_key=model_config.get("api_key", ""),
            temperature=model_config.get("temperature", -1),
            max_tokens=model_config.get("max_tokens", -1),
            top_p=model_config.get("top_p", -1),
            force_non_stream=model_config.get("force_non_stream", False),
        )
        return cls(config)

    async def create(self) -> None:
        """Initialize the AsyncOpenAI client."""
        if self._client is not None:
            return

        self._is_zhipu = "bigmodel.cn" in self._config.model_url

        self._client = AsyncOpenAI(
            api_key=self._config.api_key,
            base_url=self._config.model_url,
        )

    async def close(self) -> None:
        """Close the client connection."""
        if self._client is not None:
            await self._client.close()
            self._client = None

    def _build_api_kwargs(
        self,
        messages: List[Dict[str, Any]],
        stream_options: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build kwargs for API call."""
        kwargs: Dict[str, Any] = {
            "model": self._config.model_name,
            "messages": messages,
        }

        if self._config.temperature >= 0:
            kwargs["temperature"] = self._config.temperature
        if self._config.max_tokens > 0:
            kwargs["max_tokens"] = self._config.max_tokens
        if self._config.top_p >= 0:
            kwargs["top_p"] = self._config.top_p

        if stream_options:
            kwargs.update(stream_options)

        return kwargs

    async def stream_completion(
        self,
        messages: List[Dict[str, Any]],
        stream_options: Optional[Dict[str, Any]] = None,
    ) -> AsyncGenerator[LLMResponseChunk, None]:
        """
        Stream completion chunks from the LLM.

        Yields standardized LLMResponseChunk objects.
        """
        if self._client is None:
            await self.create()

        assert self._client is not None
        client = self._client
        kwargs = self._build_api_kwargs(messages, stream_options)

        # Zhipu doesn't support streaming in the same way
        if self._is_zhipu or self._config.force_non_stream:
            result = await self.complete(messages)
            yield result
            return

        kwargs["stream"] = True
        kwargs["stream_options"] = {"include_usage": True}

        try:
            response = await client.chat.completions.create(**kwargs)

            async for chunk in response:
                if chunk.choices:
                    delta = chunk.choices[0].delta
                    if delta.content:
                        yield LLMResponseChunk(
                            type="text",
                            data=delta.content,
                        )
                    if hasattr(delta, "reasoning_content") and delta.reasoning_content:
                        yield LLMResponseChunk(
                            type="thinking",
                            data=delta.reasoning_content,
                        )

                if hasattr(chunk, "usage") and chunk.usage:
                    yield LLMResponseChunk(
                        type="token",
                        total_token=chunk.usage.total_tokens or 0,
                        completion_tokens=chunk.usage.completion_tokens or 0,
                        prompt_tokens=chunk.usage.prompt_tokens or 0,
                    )

        except Exception as e:
            logger.error(f"LLM streaming error: {e}")
            yield LLMResponseChunk(
                type="error",
                data=str(e),
            )

    async def complete(
        self,
        messages: List[Dict[str, Any]],
    ) -> LLMResponseChunk:
        """Non-streaming completion (for repairs, retries)."""
        if self._client is None:
            await self.create()

        assert self._client is not None
        client = self._client
        kwargs = self._build_api_kwargs(messages)

        try:
            response = await client.chat.completions.create(**kwargs)

            content = ""
            if response.choices and response.choices[0].message:
                content = response.choices[0].message.content or ""

            usage = response.usage or None

            return LLMResponseChunk(
                type="text",
                data=content,
                total_token=usage.total_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
                prompt_tokens=usage.prompt_tokens if usage else 0,
            )

        except Exception as e:
            logger.error(f"LLM completion error: {e}")
            return LLMResponseChunk(
                type="error",
                data=str(e),
            )

    @staticmethod
    def should_strip_images(model_name: str) -> bool:
        """Check if model is text-only and requires image stripping."""
        return any(t in model_name.lower() for t in LLMClient.TEXT_ONLY_MODELS)
