"""Shared context for chat operations.

This dataclass carries all the state needed during a chat request,
avoiding the need for many local variables in the main method.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ChatContext:
    """
    Immutable-ish context for a single chat request.

    Contains all configuration, state, and timing data for the request.
    """

    # Identity
    message_id: str
    conversation_id: str = ""
    parent_id: str = ""
    temp_db_id: str = ""

    # Mode flags
    is_workflow: bool = False
    save_to_db: bool = False

    # Model configuration
    model_config: Dict[str, Any] = field(default_factory=dict)
    model_name: str = ""
    model_url: str = ""
    api_key: str = ""

    # Normalized parameters
    temperature: float = -1.0
    max_length: int = -1
    top_p: float = -1.0
    top_k: int = 50
    score_threshold: float = 0.0

    # Knowledge bases
    base_used: List[Dict[str, Any]] = field(default_factory=list)

    # Content
    user_message: str = ""
    system_prompt: str = ""
    supply_info: str = ""
    quote_variables: Dict[str, Any] = field(default_factory=dict)
    user_image_urls: List[str] = field(default_factory=list)

    # Workflow-specific
    history_depth: int = 5

    # Feature flags
    citation_gate_enabled: bool = False

    # Timing metrics
    t_embed_s: float = 0.0
    t_search_s: float = 0.0
    t_meta_s: float = 0.0
    t_minio_s: float = 0.0
    t_evidence_blocks_s: float = 0.0

    # Retrieval results
    rag_hits: int = 0
    evidence_block_hits: int = 0
    distinct_files: int = 0
    distinct_pages: int = 0

    # Response state
    full_response: List[str] = field(default_factory=list)
    thinking_content: List[str] = field(default_factory=list)
    assistant_text_chunks: List[str] = field(default_factory=list)
    total_token: int = 0
    completion_tokens: int = 0
    prompt_tokens: int = 0

    # Flags
    is_aborted: bool = False
    had_error: bool = False

    @classmethod
    def from_rag_request(
        cls,
        user_message_content: Any,
        message_id: str,
        model_config: Optional[Dict[str, Any]] = None,
    ) -> "ChatContext":
        """Create context for RAG chat mode."""
        # Extract fields from user_message_content
        conversation_id = getattr(user_message_content, "conversation_id", "")
        parent_id = getattr(user_message_content, "parent_id", "")
        user_message = getattr(user_message_content, "user_message", "")
        base_used = getattr(user_message_content, "base_used", [])

        return cls(
            message_id=message_id,
            conversation_id=conversation_id,
            parent_id=parent_id,
            user_message=str(user_message),
            base_used=base_used if isinstance(base_used, list) else [],
            model_config=model_config or {},
            is_workflow=False,
        )

    @classmethod
    def from_workflow_request(
        cls,
        user_message_content: Any,
        message_id: str,
        model_config: Dict[str, Any],
        *,
        system_prompt: Optional[str] = None,
        history_depth: int = 5,
        save_to_db: bool = False,
        user_image_urls: Optional[List[str]] = None,
        supply_info: str = "",
        quote_variables: Optional[Dict[str, Any]] = None,
    ) -> "ChatContext":
        """Create context for workflow mode."""
        # Extract fields from user_message_content
        conversation_id = getattr(user_message_content, "conversation_id", "")
        parent_id = getattr(user_message_content, "parent_id", "")
        user_message = getattr(user_message_content, "user_message", "")
        base_used = getattr(user_message_content, "base_used", [])

        return cls(
            message_id=message_id,
            conversation_id=conversation_id,
            parent_id=parent_id,
            user_message=str(user_message),
            base_used=base_used if isinstance(base_used, list) else [],
            model_config=model_config,
            model_name=model_config.get("model_name", ""),
            model_url=model_config.get("model_url", ""),
            api_key=model_config.get("api_key", ""),
            system_prompt=system_prompt or model_config.get("system_prompt", ""),
            history_depth=history_depth,
            save_to_db=save_to_db,
            user_image_urls=user_image_urls or [],
            supply_info=supply_info,
            quote_variables=quote_variables or {},
            is_workflow=True,
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize context to dict."""
        return {
            "message_id": self.message_id,
            "conversation_id": self.conversation_id,
            "is_workflow": self.is_workflow,
            "model_name": self.model_name,
            "rag_hits": self.rag_hits,
            "total_token": self.total_token,
        }
