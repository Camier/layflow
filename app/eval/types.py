"""Shared types for the evaluation system."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class EvalMessage:
    """Lightweight message adapter for ChatService.create_chat_stream().

    ChatService expects user_message_content with four attributes:
    user_message, conversation_id, parent_id, temp_db_id.
    This replaces the ad-hoc MockMessage classes that previously existed
    in labeler.py and query_generator.py.
    """

    user_message: str
    conversation_id: str
    parent_id: Optional[str] = None
    temp_db_id: str = ""
