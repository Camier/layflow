"""Tests for canonical event envelope backward compatibility."""

from __future__ import annotations

import json
import pytest

from app.engine.canonical.events import (
    CanonicalEvent,
    create_node_event,
    create_workflow_event,
    create_ai_chunk_event,
    create_mcp_event,
    EVENT_TYPE_NODE,
    EVENT_TYPE_WORKFLOW,
    EVENT_TYPE_AI_CHUNK,
    EVENT_TYPE_MCP,
    VALID_EVENT_TYPES,
)


class TestCanonicalEventFields:
    def test_event_has_all_required_fields(self) -> None:
        event = CanonicalEvent()
        assert hasattr(event, "event_id")
        assert hasattr(event, "seq")
        assert hasattr(event, "type")
        assert hasattr(event, "source")
        assert hasattr(event, "attempt")
        assert hasattr(event, "ts")
        assert hasattr(event, "payload")

    def test_event_id_is_uuid(self) -> None:
        event = CanonicalEvent()
        assert len(event.event_id) == 36
        assert event.event_id.count("-") == 4

    def test_event_validates_type(self) -> None:
        CanonicalEvent(type="node")
        CanonicalEvent(type="workflow")
        CanonicalEvent(type="ai_chunk")
        CanonicalEvent(type="mcp")

        with pytest.raises(ValueError, match="Invalid event type"):
            CanonicalEvent(type="invalid_type")


class TestCanonicalEventToLegacyNode:
    def test_to_legacy_node_event_basic(self) -> None:
        event = create_node_event(
            node_id="node-1",
            status="completed",
            result="done",
            error="",
            variables={"x": 1},
            seq=0,
            task_id="task-123",
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "node"
        assert legacy["node"] == "node-1"
        assert legacy["status"] == "completed"
        assert legacy["result"] == "done"
        assert legacy["error"] == ""
        assert "create_time" in legacy

    def test_to_legacy_node_event_with_pause_status(self) -> None:
        event = create_node_event(
            node_id="node-2",
            status="pause",
            result="",
            error="",
            seq=1,
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "node"
        assert legacy["node"] == "node-2"
        assert legacy["status"] == "pause"

    def test_to_legacy_node_event_with_vlm_input_status(self) -> None:
        event = create_node_event(
            node_id="node-3",
            status="vlm_input",
            result="",
            error="",
            seq=2,
        )
        legacy = event.to_legacy()

        assert legacy["status"] == "vlm_input"


class TestCanonicalEventToLegacyWorkflow:
    def test_to_legacy_workflow_event_completed(self) -> None:
        event = create_workflow_event(
            status="completed",
            result={"output": "success"},
            error="",
            seq=10,
            task_id="task-456",
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "workflow"
        assert legacy["status"] == "completed"
        assert "create_time" in legacy

    def test_to_legacy_workflow_event_failed(self) -> None:
        event = create_workflow_event(
            status="failed",
            result="",
            error="Something went wrong",
            seq=11,
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "workflow"
        assert legacy["status"] == "failed"
        assert legacy["error"] == "Something went wrong"


class TestCanonicalEventToLegacyAiChunk:
    def test_to_legacy_ai_chunk_event(self) -> None:
        event = create_ai_chunk_event(
            data="chunk data here",
            seq=5,
            node_id="node-4",
            message_id="msg-789",
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "ai_chunk"
        assert legacy["node_id"] == "node-4"
        assert legacy["message_id"] == "msg-789"
        assert legacy["data"] == "chunk data here"
        assert "create_time" in legacy


class TestCanonicalEventToLegacyMcp:
    def test_to_legacy_mcp_event(self) -> None:
        event = create_mcp_event(
            data="mcp response",
            seq=6,
            node_id="node-5",
            message_id="msg-101",
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "mcp"
        assert legacy["node_id"] == "node-5"
        assert legacy["message_id"] == "msg-101"
        assert legacy["data"] == "mcp response"
        assert "create_time" in legacy


class TestCanonicalEventToRedisFields:
    def test_to_redis_fields_contains_legacy_fields(self) -> None:
        event = create_node_event(
            node_id="node-redis",
            status="running",
            result="processing",
            error="",
            seq=0,
        )
        fields = event.to_redis_fields()

        assert fields["type"] == "node"
        assert fields["node"] == "node-redis"
        assert fields["status"] == "running"
        assert fields["result"] == "processing"
        assert "create_time" in fields

    def test_to_redis_fields_contains_canonical_fields(self) -> None:
        event = create_node_event(
            node_id="node-canonical",
            status="completed",
            seq=42,
            source="engine",
            attempt=1,
        )
        fields = event.to_redis_fields()

        assert "_canonical_event_id" in fields
        assert fields["_canonical_seq"] == "42"
        assert fields["_canonical_source"] == "engine"
        assert fields["_canonical_attempt"] == "1"
        assert "_canonical_ts" in fields
        assert "_canonical_payload" in fields

    def test_to_redis_fields_all_strings(self) -> None:
        event = create_node_event(
            node_id="node-str",
            status="completed",
            result={"key": "value"},
            seq=0,
        )
        fields = event.to_redis_fields()

        for key, value in fields.items():
            assert isinstance(value, str), f"Field {key} is not a string: {type(value)}"

    def test_to_redis_fields_payload_is_json(self) -> None:
        event = create_node_event(
            node_id="node-json",
            status="completed",
            result={"nested": {"data": 123}},
            seq=0,
        )
        fields = event.to_redis_fields()

        payload = json.loads(fields["_canonical_payload"])
        assert payload["node_id"] == "node-json"
        assert payload["status"] == "completed"


class TestCanonicalEventFromLegacy:
    def test_from_legacy_node_event(self) -> None:
        legacy = {
            "type": "node",
            "node": "node-legacy",
            "status": "completed",
            "result": "legacy result",
            "error": "",
            "variables": "{}",
            "create_time": "2026-03-03T10:00:00+08:00",
        }
        event = CanonicalEvent.from_legacy(legacy, seq=100)

        assert event.type == "node"
        assert event.node_id == "node-legacy"
        assert event.payload["status"] == "completed"
        assert event.payload["result"] == "legacy result"
        assert event.seq == 100

    def test_from_legacy_workflow_event(self) -> None:
        legacy = {
            "type": "workflow",
            "status": "failed",
            "result": "",
            "error": "Workflow error",
            "create_time": "2026-03-03T10:00:00+08:00",
        }
        event = CanonicalEvent.from_legacy(legacy, seq=200, source="test")

        assert event.type == "workflow"
        assert event.source == "test"
        assert event.payload["status"] == "failed"
        assert event.payload["error"] == "Workflow error"

    def test_from_legacy_ai_chunk_event(self) -> None:
        legacy = {
            "type": "ai_chunk",
            "node_id": "node-ai",
            "message_id": "msg-ai",
            "data": "AI chunk data",
            "create_time": "2026-03-03T10:00:00+08:00",
        }
        event = CanonicalEvent.from_legacy(legacy, seq=300)

        assert event.type == "ai_chunk"
        assert event.node_id == "node-ai"
        assert event.payload["message_id"] == "msg-ai"


class TestSseLegacyEventCompatibility:
    def test_legacy_fields_match_sse_parser_expectations_node(self) -> None:
        event = create_node_event(
            node_id="node-sse",
            status="running",
            result="sse result",
            error="",
            variables={"var": "val"},
            seq=0,
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "node"
        assert legacy["node"] == "node-sse"
        assert legacy["status"] == "running"
        assert "result" in legacy
        assert "error" in legacy
        assert "variables" in legacy
        assert "create_time" in legacy

    def test_legacy_fields_match_sse_parser_expectations_workflow(self) -> None:
        event = create_workflow_event(
            status="completed",
            result="done",
            error="",
            seq=0,
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "workflow"
        assert legacy["status"] == "completed"
        assert "result" in legacy
        assert "error" in legacy
        assert "create_time" in legacy

    def test_legacy_fields_match_sse_parser_expectations_ai_chunk(self) -> None:
        event = create_ai_chunk_event(
            data="chunk",
            node_id="node-1",
            message_id="msg-1",
            seq=0,
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "ai_chunk"
        assert "node_id" in legacy
        assert "message_id" in legacy
        assert "data" in legacy
        assert "create_time" in legacy

    def test_legacy_fields_match_sse_parser_expectations_mcp(self) -> None:
        event = create_mcp_event(
            data="mcp data",
            node_id="node-2",
            message_id="msg-2",
            seq=0,
        )
        legacy = event.to_legacy()

        assert legacy["type"] == "mcp"
        assert "node_id" in legacy
        assert "message_id" in legacy
        assert "data" in legacy
        assert "create_time" in legacy


class TestEventEnveloperoundTrip:
    def test_node_event_roundtrip(self) -> None:
        original = create_node_event(
            node_id="node-roundtrip",
            status="completed",
            result="roundtrip result",
            error="",
            variables={"key": "value"},
            seq=10,
            source="test",
            attempt=2,
        )

        legacy = original.to_legacy()
        reconstructed = CanonicalEvent.from_legacy(
            legacy, seq=10, source="test", attempt=2
        )

        assert reconstructed.type == original.type
        assert reconstructed.node_id == original.node_id
        assert reconstructed.payload["status"] == original.payload["status"]

    def test_workflow_event_roundtrip(self) -> None:
        original = create_workflow_event(
            status="completed",
            result="workflow result",
            error="",
            seq=20,
            source="engine",
        )

        legacy = original.to_legacy()
        reconstructed = CanonicalEvent.from_legacy(legacy, seq=20, source="engine")

        assert reconstructed.type == original.type
        assert reconstructed.payload["status"] == original.payload["status"]
