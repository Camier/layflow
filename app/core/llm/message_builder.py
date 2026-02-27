"""Message building for ChatService.

This module handles history loading, content assembly, and message
structure building for both RAG chat and workflow modes.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, cast

from app.core.logging import logger
from app.retrieval.message import find_depth_parent_mesage


async def load_chat_history(
    conversation_id: str,
    parent_id: Optional[str],
    history_depth: int = 5,
    is_workflow: bool = False,
) -> List[Dict[str, Any]]:
    """Load chat history from parent messages.

    Args:
        conversation_id: Conversation/chatflow ID
        parent_id: Parent message ID to start from
        history_depth: Maximum depth of history to load
        is_workflow: Whether this is a workflow chatflow

    Returns:
        List of historical messages in chronological order
    """
    if not parent_id:
        return []

    if is_workflow:
        logger.info(
            f"{conversation_id} chatflow memory enabled, fetching parent nodes..."
        )
        history_messages = await find_depth_parent_mesage(
            conversation_id,
            parent_id,
            MAX_PARENT_DEPTH=history_depth,
            chatflow=True,
        )
    else:
        history_messages = await find_depth_parent_mesage(
            conversation_id,
            parent_id,
            MAX_PARENT_DEPTH=5,
        )

    return history_messages


def build_system_message(system_prompt: str) -> List[Dict[str, Any]]:
    """Build system message if prompt is provided.

    Args:
        system_prompt: System prompt text

    Returns:
        List containing system message dict, or empty list
    """
    if not system_prompt:
        return []

    return [
        {
            "role": "system",
            "content": [{"type": "text", "text": system_prompt}],
        }
    ]


def append_history_to_messages(
    messages: List[Dict[str, Any]],
    history_messages: List[Dict[str, Any]],
) -> None:
    """Append history messages to the messages list in order.

    History is reversed to maintain chronological order.

    Args:
        messages: Messages list to append to (modified in place)
        history_messages: Historical messages to append
    """
    for i in range(len(history_messages), 0, -1):
        messages.append(history_messages[i - 1])


def build_user_message(
    user_text: str,
    content: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build user message with content array.

    Args:
        user_text: User's text message
        content: Content array (may include images, RAG sources, etc.)

    Returns:
        User message dict
    """
    content.append({"type": "text", "text": user_text})
    return {"role": "user", "content": content}


def should_strip_images(model_name: str) -> bool:
    """Check if images should be stripped for text-only models.

    Some OpenAI-compatible endpoints are text-only even when the
    workflow is "VLM"-shaped.

    Args:
        model_name: Model identifier

    Returns:
        True if images should be stripped
    """
    m = (model_name or "").lower().strip()
    return (
        "deepseek" in m  # DeepSeek OpenAI-compatible endpoints are text-only
        or m.startswith("ollama-")  # LiteLLM's ollama-* models are typically text-only
        or m.startswith("ollama/")  # defensive: some configs use ollama/<name>
    )


def strip_images_from_messages(messages: List[Dict[str, Any]]) -> None:
    """Strip image content from messages for text-only models.

    Args:
        messages: Messages list to filter (modified in place)
    """
    for msg in messages:
        if isinstance(msg.get("content"), list):
            msg["content"] = [
                item
                for item in msg["content"]
                if not (
                    isinstance(item, dict) and item.get("type") == "image_url"
                )
            ]


async def build_initial_messages(
    system_prompt: str,
    conversation_id: str,
    parent_id: Optional[str],
    history_depth: int = 5,
    is_workflow: bool = False,
) -> List[Dict[str, Any]]:
    """Build initial messages array with system prompt and history.

    This is a convenience function that combines system message building
    and history loading.

    Args:
        system_prompt: System prompt text
        conversation_id: Conversation/chatflow ID
        parent_id: Parent message ID
        history_depth: Maximum history depth
        is_workflow: Whether this is a workflow context

    Returns:
        List of messages
    """
    messages = build_system_message(system_prompt)

    if system_prompt:
        logger.info(
            f"chat '{conversation_id} uses system prompt'"
        )

    if parent_id:
        history = await load_chat_history(
            conversation_id, parent_id, history_depth, is_workflow
        )
        append_history_to_messages(messages, history)

    return messages


def prepare_user_text(
    user_message: str,
    supply_info: str = "",
    is_workflow: bool = False,
) -> str:
    """Prepare user text with optional supply info.

    Args:
        user_message: Base user message
        supply_info: Additional context from MCP/tools (workflow mode)
        is_workflow: Whether to append supply info

    Returns:
        Prepared user text
    """
    if is_workflow and supply_info:
        return user_message + supply_info
    return user_message


class MessageBuilder:
    """Builder class for constructing chat messages."""

    def __init__(
        self,
        system_prompt: str = "",
        conversation_id: str = "",
        history_depth: int = 5,
        is_workflow: bool = False,
    ):
        self.system_prompt = system_prompt
        self.conversation_id = conversation_id
        self.history_depth = history_depth
        self.is_workflow = is_workflow
        self.messages: List[Dict[str, Any]] = []
        self.content: List[Dict[str, Any]] = []

    async def load_history(self, parent_id: Optional[str]) -> "MessageBuilder":
        """Load and append history to messages."""
        if parent_id:
            history = await load_chat_history(
                self.conversation_id,
                parent_id,
                self.history_depth,
                self.is_workflow,
            )
            append_history_to_messages(self.messages, history)
        return self

    def add_system_prompt(self) -> "MessageBuilder":
        """Add system prompt if present."""
        if self.system_prompt:
            self.messages = build_system_message(self.system_prompt)
            logger.info(f"chat '{self.conversation_id} uses system prompt'")
        return self

    def add_user_content(
        self,
        user_text: str,
        supply_info: str = "",
    ) -> "MessageBuilder":
        """Build and append user message."""
        prepared_text = prepare_user_text(
            user_text, supply_info, self.is_workflow
        )
        user_msg = build_user_message(prepared_text, self.content)
        self.messages.append(user_msg)
        return self

    def prepare_for_model(
        self,
        model_name: str,
        replace_image_content_func=None,
    ) -> tuple[List[Dict[str, Any]], float]:
        """Prepare messages for the specific model.

        Args:
            model_name: Model identifier
            replace_image_content_func: Async function to replace image content

        Returns:
            Tuple of (prepared_messages, minio_time)
        """
        import time

        t_minio_s = 0.0

        if should_strip_images(model_name):
            logger.info(
                "Stripping image content for text-only model compatibility | model=%s",
                model_name,
            )
            send_messages = self.messages
            strip_images_from_messages(send_messages)
        elif replace_image_content_func:
            t_start = time.perf_counter()
            import asyncio
            send_messages = asyncio.get_event_loop().run_until_complete(
                replace_image_content_func(self.messages)
            )
            t_minio_s = time.perf_counter() - t_start
        else:
            send_messages = self.messages

        return send_messages, t_minio_s

    async def prepare_for_model_async(
        self,
        model_name: str,
        replace_image_content_func=None,
    ) -> tuple[List[Dict[str, Any]], float]:
        """Prepare messages for the specific model (async version).

        Args:
            model_name: Model identifier
            replace_image_content_func: Async function to replace image content

        Returns:
            Tuple of (prepared_messages, minio_time)
        """
        import time

        t_minio_s = 0.0

        if should_strip_images(model_name):
            logger.info(
                "Stripping image content for text-only model compatibility | model=%s",
                model_name,
            )
            send_messages = list(self.messages)  # Copy to avoid mutation
            strip_images_from_messages(send_messages)
        elif replace_image_content_func:
            t_start = time.perf_counter()
            send_messages = await replace_image_content_func(self.messages)
            t_minio_s = time.perf_counter() - t_start
        else:
            send_messages = self.messages

        return send_messages, t_minio_s

    def build(self) -> List[Dict[str, Any]]:
        """Return the built messages list."""
        return self.messages
