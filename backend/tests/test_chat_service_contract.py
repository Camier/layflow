from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.core.llm.chat_service import ChatService


def _run_first_chunk(async_gen):
    return asyncio.run(anext(async_gen))


def test_workflow_mode_requires_model_config() -> None:
    gen = ChatService.create_chat_stream(
        user_message_content=SimpleNamespace(),
        is_workflow=True,
        message_id="msg-1",
    )

    with pytest.raises(ValueError, match="requires model_config"):
        _run_first_chunk(gen)


def test_workflow_mode_requires_message_id() -> None:
    gen = ChatService.create_chat_stream(
        user_message_content=SimpleNamespace(),
        is_workflow=True,
        model_config={"model_name": "placeholder"},
    )

    with pytest.raises(ValueError, match="requires message_id"):
        _run_first_chunk(gen)


def test_workflow_mode_requires_model_config_keys() -> None:
    gen = ChatService.create_chat_stream(
        user_message_content=SimpleNamespace(),
        is_workflow=True,
        message_id="msg-1",
        model_config={
            "model_name": "gpt-4o-mini",
            "model_url": "http://127.0.0.1:4000/v1",
            # missing api_key/base_used by contract
        },
    )

    with pytest.raises(ValueError, match="missing required keys"):
        _run_first_chunk(gen)


def test_rag_mode_requires_message_id() -> None:
    gen = ChatService.create_chat_stream(
        user_message_content=SimpleNamespace(),
        is_workflow=False,
        message_id=None,
    )

    with pytest.raises(ValueError, match="RAG mode requires message_id"):
        _run_first_chunk(gen)


def test_model_name_must_be_present_in_workflow_mode() -> None:
    gen = ChatService.create_chat_stream(
        user_message_content=SimpleNamespace(),
        is_workflow=True,
        message_id="msg-1",
        model_config={
            "model_name": "",
            "model_url": "http://127.0.0.1:4000/v1",
            "api_key": "test-key",
            "base_used": [],
            "temperature": -1,
            "max_length": -1,
            "top_P": -1,
            "top_K": -1,
            "score_threshold": -1,
        },
    )

    with pytest.raises(ValueError, match="missing model_name"):
        _run_first_chunk(gen)


def test_optional_openai_args_omit_sentinel_values() -> None:
    args = ChatService._build_optional_openai_args(
        model_name="gpt-4o-mini",
        temperature=-1,
        max_length=-1,
        top_p=-1,
    )
    assert args == {}


def test_optional_openai_args_include_non_sentinel_values() -> None:
    args = ChatService._build_optional_openai_args(
        model_name="gpt-4o-mini",
        temperature=0.2,
        max_length=2048,
        top_p=0.9,
    )
    assert args == {"temperature": 0.2, "max_tokens": 2048, "top_p": 0.9}


def test_normalizer_wrappers_preserve_current_bounds() -> None:
    assert ChatService._normalize_temperature(-3.0) == 0
    assert ChatService._normalize_temperature(4.0) == 2
    assert ChatService._normalize_max_length(3) == 1024
    assert ChatService._normalize_max_length(2_000_000) == 1_048_576
    assert ChatService._normalize_top_p(-2.0) == 0
    assert ChatService._normalize_top_p(2.0) == 1
