"""Chat persistence for ChatService.

This module handles database persistence for chatflow and conversation
turns in both RAG and workflow modes.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, cast

from app.core.logging import logger


async def get_repo_manager():
    """Get the repository manager instance.

    Lazy import to avoid requiring Mongo/Motor for workflow-only runs.

    Returns:
        Repository manager instance
    """
    from app.db.repositories.repository_manager import get_repository_manager
    return await get_repository_manager()


async def save_chatflow_turn(
    repo_manager: Any,
    conversation_id: str,
    message_id: str,
    parent_message_id: Optional[str],
    user_message: Dict[str, Any],
    ai_message: Dict[str, Any],
    temp_db: Optional[str],
    file_used: List[Dict[str, Any]],
    total_token: int,
    completion_tokens: int,
    prompt_tokens: int,
    quote_variables: Optional[Dict[str, Any]] = None,
) -> None:
    """Save a chatflow turn to the database.

    Args:
        repo_manager: Repository manager instance
        conversation_id: Chatflow ID
        message_id: Current message ID
        parent_message_id: Parent message ID
        user_message: User message dict
        ai_message: AI response message dict
        temp_db: Temporary database ID
        file_used: List of files used in retrieval
        total_token: Total tokens used
        completion_tokens: Completion tokens used
        prompt_tokens: Prompt tokens used
        quote_variables: Template variable replacements
    """
    from app.engine.utils import replace_template

    ai_response = ai_message.get("content", "")
    if quote_variables:
        ai_response = replace_template(ai_response, quote_variables)
        ai_message = {"role": "assistant", "content": ai_response}

    logger.info(f"chatflow {conversation_id} saving to mongodb...")

    await repo_manager.chatflow.chatflow_add_turn(
        chatflow_id=conversation_id,
        message_id=message_id,
        parent_message_id=parent_message_id,
        user_message=cast(Any, user_message),
        temp_db=temp_db,
        ai_message=cast(Any, ai_message),
        file_used=file_used,
        status="",
        total_token=total_token,
        completion_tokens=completion_tokens,
        prompt_tokens=prompt_tokens,
    )


async def save_conversation_turn(
    repo_manager: Any,
    conversation_id: str,
    message_id: str,
    parent_message_id: Optional[str],
    user_message: Dict[str, Any],
    ai_message: Dict[str, Any],
    temp_db: Optional[str],
    file_used: List[Dict[str, Any]],
    status: str,
    total_token: int,
    completion_tokens: int,
    prompt_tokens: int,
) -> None:
    """Save a conversation turn to the database (RAG mode).

    Args:
        repo_manager: Repository manager instance
        conversation_id: Conversation ID
        message_id: Current message ID
        parent_message_id: Parent message ID
        user_message: User message dict
        ai_message: AI response message dict
        temp_db: Temporary database ID
        file_used: List of files used in retrieval
        status: Turn status (completed, aborted, failed)
        total_token: Total tokens used
        completion_tokens: Completion tokens used
        prompt_tokens: Prompt tokens used
    """
    try:
        await repo_manager.conversation.add_turn(
            conversation_id=conversation_id,
            message_id=message_id,
            parent_message_id=parent_message_id,
            user_message=cast(Any, user_message),
            temp_db=temp_db,
            ai_message=cast(Any, ai_message),
            file_used=file_used,
            status=status,
            total_token=total_token,
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
        )
        logger.info(f"Save conversation {conversation_id} to mongodb")
    except Exception as db_error:
        logger.error(
            f"Failed to persist chat turn for conversation {conversation_id}: {db_error}"
        )


def determine_status(
    is_aborted: bool,
    had_error: bool,
) -> str:
    """Determine the status for a conversation turn.

    Args:
        is_aborted: Whether the request was aborted
        had_error: Whether an error occurred

    Returns:
        Status string
    """
    if is_aborted:
        return "aborted"
    elif had_error:
        return "failed"
    else:
        return "completed"


def build_user_chatflow_input(
    user_image_urls: Optional[List[Dict[str, Any]]],
    user_images: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Build user input for chatflow persistence.

    Args:
        user_image_urls: User-provided image URLs
        user_images: Images from RAG retrieval

    Returns:
        User message dict for persistence
    """
    if not user_image_urls:
        user_image_urls = user_images
    return {"role": "user", "content": user_image_urls}


class ChatPersistence:
    """Handler for chat persistence operations."""

    def __init__(
        self,
        conversation_id: str,
        message_id: str,
        parent_message_id: Optional[str] = None,
        is_workflow: bool = False,
        save_to_db: bool = False,
    ):
        self.conversation_id = conversation_id
        self.message_id = message_id
        self.parent_message_id = parent_message_id
        self.is_workflow = is_workflow
        self.save_to_db = save_to_db
        self.repo_manager: Optional[Any] = None

    async def ensure_repo_manager(self) -> Any:
        """Ensure repository manager is initialized.

        Returns:
            Repository manager instance
        """
        if self.repo_manager is None:
            self.repo_manager = await get_repo_manager()
        return self.repo_manager

    async def save_turn(
        self,
        user_message: Dict[str, Any],
        ai_response: str,
        temp_db: Optional[str],
        file_used: List[Dict[str, Any]],
        user_images: List[Dict[str, Any]],
        user_image_urls: Optional[List[Dict[str, Any]]],
        total_token: int,
        completion_tokens: int,
        prompt_tokens: int,
        is_aborted: bool = False,
        had_error: bool = False,
        quote_variables: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Save the chat turn to the appropriate database.

        Args:
            user_message: User message dict (RAG mode)
            ai_response: AI response text
            temp_db: Temporary database ID
            file_used: Files used in retrieval
            user_images: Images from RAG
            user_image_urls: User-provided image URLs
            total_token: Total tokens
            completion_tokens: Completion tokens
            prompt_tokens: Prompt tokens
            is_aborted: Whether request was aborted
            had_error: Whether an error occurred
            quote_variables: Template variable replacements
        """
        if self.is_workflow and self.save_to_db:
            await self._save_chatflow_turn(
                ai_response=ai_response,
                temp_db=temp_db,
                file_used=file_used,
                user_images=user_images,
                user_image_urls=user_image_urls,
                total_token=total_token,
                completion_tokens=completion_tokens,
                prompt_tokens=prompt_tokens,
                quote_variables=quote_variables,
            )
        elif not self.is_workflow:
            await self._save_conversation_turn(
                user_message=user_message,
                ai_response=ai_response,
                temp_db=temp_db,
                file_used=file_used,
                total_token=total_token,
                completion_tokens=completion_tokens,
                prompt_tokens=prompt_tokens,
                is_aborted=is_aborted,
                had_error=had_error,
            )

    async def _save_chatflow_turn(
        self,
        ai_response: str,
        temp_db: Optional[str],
        file_used: List[Dict[str, Any]],
        user_images: List[Dict[str, Any]],
        user_image_urls: Optional[List[Dict[str, Any]]],
        total_token: int,
        completion_tokens: int,
        prompt_tokens: int,
        quote_variables: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Internal: save chatflow turn."""
        repo_manager = await self.ensure_repo_manager()

        ai_message = {"role": "assistant", "content": ai_response}
        user_chatflow_input = build_user_chatflow_input(user_image_urls, user_images)

        await save_chatflow_turn(
            repo_manager=repo_manager,
            conversation_id=self.conversation_id,
            message_id=self.message_id,
            parent_message_id=self.parent_message_id,
            user_message=user_chatflow_input,
            ai_message=ai_message,
            temp_db=temp_db,
            file_used=file_used,
            total_token=total_token,
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
            quote_variables=quote_variables,
        )

    async def _save_conversation_turn(
        self,
        user_message: Dict[str, Any],
        ai_response: str,
        temp_db: Optional[str],
        file_used: List[Dict[str, Any]],
        total_token: int,
        completion_tokens: int,
        prompt_tokens: int,
        is_aborted: bool,
        had_error: bool,
    ) -> None:
        """Internal: save conversation turn."""
        repo_manager = await self.ensure_repo_manager()

        ai_message = {"role": "assistant", "content": ai_response}
        status = determine_status(is_aborted, had_error)

        await save_conversation_turn(
            repo_manager=repo_manager,
            conversation_id=self.conversation_id,
            message_id=self.message_id,
            parent_message_id=self.parent_message_id,
            user_message=user_message,
            ai_message=ai_message,
            temp_db=temp_db,
            file_used=file_used,
            status=status,
            total_token=total_token,
            completion_tokens=completion_tokens,
            prompt_tokens=prompt_tokens,
        )
