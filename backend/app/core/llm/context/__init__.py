"""Chat context management.

This module provides context management for chat operations:

Classes:
    ChatContext: Shared state dataclass for chat requests
        - Identity: message_id, conversation_id, parent_id
        - Model configuration: model_name, model_url, temperature, etc.
        - Content: user_message, system_prompt, supply_info
        - Metrics: timing, token counts, retrieval stats
        - Factory methods: from_rag_request(), from_workflow_request()

    HistoryProvider: Chat history retrieval service
        - get_history(): Retrieve conversation history from MongoDB
        - Supports both conversation and chatflow collections

Usage:
    from app.core.llm.context import ChatContext, HistoryProvider

    # Create context for RAG mode
    ctx = ChatContext.from_rag_request(user_message_content, message_id)

    # Create context for workflow mode
    ctx = ChatContext.from_workflow_request(
        user_message_content, message_id, model_config,
        history_depth=10, save_to_db=True
    )

    # Retrieve history
    history = await HistoryProvider.get_history(
        conversation_id, parent_id, max_depth=5
    )
"""

from .chat_context import ChatContext
from .history_provider import HistoryProvider

__all__ = ["ChatContext", "HistoryProvider"]
