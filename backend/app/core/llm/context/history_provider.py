"""Chat history retrieval service.

Responsibilities:
- Fetch parent messages from MongoDB
- Support both conversation and chatflow collections
- Respect depth limits
"""

from __future__ import annotations

from typing import Any, Dict, List


class HistoryProvider:
    """
    Retrieve chat history from database.

    Single responsibility: Chat history retrieval.
    """

    @staticmethod
    async def get_history(
        conversation_id: str,
        parent_id: str,
        max_depth: int = 5,
        is_chatflow: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve conversation history up to max_depth.

        Args:
            conversation_id: Conversation/chatflow ID
            parent_id: Parent message ID to start from
            max_depth: Maximum number of messages to retrieve
            is_chatflow: If True, use chatflow collection; else conversation

        Returns:
            List of message dicts in chronological order
        """
        from app.retrieval.message import find_depth_parent_mesage

        if not conversation_id or not parent_id:
            return []

        try:
            history = await find_depth_parent_mesage(
                conversation_id,
                parent_id,
                max_depth,
                is_chatflow,
            )
            return history if history else []
        except Exception as e:
            # Log but don't fail - history is optional
            from app.core.logging import logger

            logger.warning(f"Failed to retrieve history: {e}")
            return []
