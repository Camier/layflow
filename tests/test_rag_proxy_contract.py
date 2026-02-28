from __future__ import annotations

import numpy as np

from services.rag_proxy.app import (
    _filter_blocks_to_scope,
    _normalize_query_embedding_payload,
    _public_error_message,
)


def test_normalize_query_embedding_payload_promotes_1d() -> None:
    payload = [0.1, 0.2, 0.3]
    vecs = _normalize_query_embedding_payload(payload)
    assert len(vecs) == 1
    assert np.allclose(np.asarray(vecs[0], dtype=np.float32), np.asarray(payload, dtype=np.float32))


def test_normalize_query_embedding_payload_preserves_2d() -> None:
    payload = [[0.1, 0.2], [0.3, 0.4]]
    vecs = _normalize_query_embedding_payload(payload)
    assert len(vecs) == 2
    assert np.allclose(np.asarray(vecs, dtype=np.float32), np.asarray(payload, dtype=np.float32))


def test_normalize_query_embedding_payload_rejects_3d() -> None:
    payload = [[[0.1, 0.2], [0.3, 0.4]]]
    assert _normalize_query_embedding_payload(payload) == []


def test_filter_blocks_to_scope_file_and_page_constraints() -> None:
    blocks = [
        {"file_id": "f1", "page_number": 1, "score": 0.9},
        {"file_id": "f1", "page_number": 3, "score": 0.8},
        {"file_id": "f2", "page_number": 2, "score": 0.7},
    ]
    filtered = _filter_blocks_to_scope(
        blocks,
        file_ids=["f1", "f2"],
        pages=[("f1", 1)],
    )
    assert filtered == [{"file_id": "f1", "page_number": 1, "score": 0.9}]


def test_public_error_message_sanitizes_exception_details() -> None:
    message = _public_error_message(
        RuntimeError("database timeout on host=10.0.0.42"),
        fallback="Internal error",
    )
    assert message == "Internal error"
