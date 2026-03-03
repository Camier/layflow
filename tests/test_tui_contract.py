from __future__ import annotations

import pytest

from app.engine.canonical.tui_contract import (
    NodeSnapshot,
    NodeStatus,
    NodeType,
    WorkflowSnapshot,
    create_node_snapshot,
    create_workflow_snapshot,
    sanitize_dict,
    sanitize_value,
    truncate_result,
)


class TestNodeSnapshot:
    def test_node_snapshot_basic_fields(self) -> None:
        node = NodeSnapshot(
            node_id="node-1",
            type=NodeType.CODE,
            name="Execute Code",
            status=NodeStatus.COMPLETED,
        )
        assert node.node_id == "node-1"
        assert node.type == NodeType.CODE
        assert node.name == "Execute Code"
        assert node.status == NodeStatus.COMPLETED
        assert node.attempt == 1

    def test_node_snapshot_all_fields(self) -> None:
        node = NodeSnapshot(
            node_id="node-2",
            type=NodeType.VLM,
            name="LLM Call",
            status=NodeStatus.RUNNING,
            attempt=3,
            start_time="2026-03-03T10:00:00Z",
            end_time="2026-03-03T10:01:00Z",
            duration=60.0,
            error=None,
            result_excerpt="Processing...",
            seq_context=1,
        )
        assert node.attempt == 3
        assert node.duration == 60.0
        assert node.seq_context == 1


class TestWorkflowSnapshot:
    def test_workflow_snapshot_basic(self) -> None:
        workflow = WorkflowSnapshot(
            run_id="task-123",
            status=NodeStatus.RUNNING,
        )
        assert workflow.run_id == "task-123"
        assert workflow.status == NodeStatus.RUNNING
        assert workflow.nodes == {}
        assert workflow.latest_seq == 0

    def test_workflow_snapshot_with_nodes(self) -> None:
        node = NodeSnapshot(
            node_id="node-1",
            type=NodeType.START,
            name="Start",
            status=NodeStatus.COMPLETED,
        )
        workflow = WorkflowSnapshot(
            run_id="task-456",
            status=NodeStatus.COMPLETED,
            nodes={"node-1": node},
            latest_seq=5,
            created_at="2026-03-03T09:00:00Z",
        )
        assert len(workflow.nodes) == 1
        assert workflow.latest_seq == 5


class TestTruncateResult:
    def test_truncate_short_string(self) -> None:
        result = truncate_result("short")
        assert result == "short"

    def test_truncate_long_string(self) -> None:
        long_str = "a" * 200
        result = truncate_result(long_str)
        assert len(result) == 120
        assert result.endswith("...")

    def test_truncate_dict(self) -> None:
        data = {"key": "value", "items": [1, 2, 3]}
        result = truncate_result(data)
        assert "key" in result
        assert "items" in result

    def test_truncate_none(self) -> None:
        result = truncate_result(None)
        assert result is None

    def test_truncate_empty_string(self) -> None:
        result = truncate_result("")
        assert result is None

    def test_truncate_custom_limit(self) -> None:
        long_str = "x" * 200
        result = truncate_result(long_str, limit=50)
        assert len(result) == 50
        assert "..." in result


class TestSanitizeValue:
    def test_sanitize_dict_with_api_key(self) -> None:
        data = {"api_key": "secret123", "name": "test"}
        result = sanitize_value(data)
        assert result["api_key"] == "[REDACTED]"
        assert result["name"] == "test"

    def test_sanitize_nested_dict(self) -> None:
        data = {"outer": {"apiKey": "secret", "safe": "value"}}
        result = sanitize_value(data)
        assert result["outer"]["apiKey"] == "[REDACTED]"
        assert result["outer"]["safe"] == "value"

    def test_sanitize_list(self) -> None:
        data = ["api_key", "normal"]
        result = sanitize_value(data)
        assert result[0] == "[REDACTED]"
        assert result[1] == "normal"

    def test_sanitize_string_sensitive(self) -> None:
        result = sanitize_value("Bearer token123")
        assert result == "[REDACTED]"

    def test_sanitize_none(self) -> None:
        result = sanitize_value(None)
        assert result is None

    def test_sanitize_password_field(self) -> None:
        data = {"password": "mypassword", "description": "User password"}
        result = sanitize_value(data)
        assert result["password"] == "[REDACTED]"
        assert result["description"] == "[REDACTED]"


class TestSanitizeDict:
    def test_sanitize_dict_basic(self) -> None:
        data = {"api_key": "secret", "name": "test"}
        result = sanitize_dict(data)
        assert result["api_key"] == "[REDACTED]"
        assert result["name"] == "test"

    def test_sanitize_dict_all_sensitive_keys(self) -> None:
        data = {
            "api_key": "key1",
            "apiKey": "key2",
            "api-key": "key3",
            "password": "pass",
            "secret": "sec",
            "token": "tok",
            "credential": "cred",
            "safe_field": "safe",
        }
        result = sanitize_dict(data)
        assert result["api_key"] == "[REDACTED]"
        assert result["apiKey"] == "[REDACTED]"
        assert result["api-key"] == "[REDACTED]"
        assert result["password"] == "[REDACTED]"
        assert result["secret"] == "[REDACTED]"
        assert result["token"] == "[REDACTED]"
        assert result["credential"] == "[REDACTED]"
        assert result["safe_field"] == "safe"


class TestCreateNodeSnapshot:
    def test_create_node_snapshot_defaults(self) -> None:
        node = create_node_snapshot(
            node_id="node-1",
            node_type="code",
            name="Test Node",
            status="completed",
        )
        assert node.node_id == "node-1"
        assert node.type == NodeType.CODE
        assert node.status == NodeStatus.COMPLETED
        assert node.attempt == 1

    def test_create_node_snapshot_with_result(self) -> None:
        long_result = "x" * 200
        node = create_node_snapshot(
            node_id="node-1",
            node_type="vlm",
            name="LLM",
            status="running",
            result=long_result,
            truncate_limit=50,
        )
        assert len(node.result_excerpt) == 50
        assert "..." in node.result_excerpt

    def test_create_node_snapshot_sanitizes_error(self) -> None:
        node = create_node_snapshot(
            node_id="node-1",
            node_type="code",
            name="Code",
            status="failed",
            error={"api_key": "leaked"},
        )
        assert node.error == {"api_key": "[REDACTED]"}

    def test_create_node_snapshot_duration_calculation(self) -> None:
        node = create_node_snapshot(
            node_id="node-1",
            node_type="start",
            name="Start",
            status="completed",
            start_time="2026-03-03T10:00:00Z",
            end_time="2026-03-03T10:01:30Z",
        )
        assert node.duration == 90.0


class TestCreateWorkflowSnapshot:
    def test_create_workflow_snapshot_defaults(self) -> None:
        workflow = create_workflow_snapshot(
            run_id="task-123",
            status="running",
        )
        assert workflow.run_id == "task-123"
        assert workflow.status == NodeStatus.RUNNING
        assert workflow.created_at is not None
        assert workflow.nodes == {}

    def test_create_workflow_with_nodes(self) -> None:
        node = create_node_snapshot(
            node_id="node-1",
            node_type="start",
            name="Start",
            status="completed",
        )
        workflow = create_workflow_snapshot(
            run_id="task-456",
            status="completed",
            nodes={"node-1": node},
            latest_seq=10,
        )
        assert len(workflow.nodes) == 1
        assert workflow.latest_seq == 10


class TestInspectSnapshot:
    def test_inspect_snapshot_schema(self) -> None:
        node = NodeSnapshot(
            node_id="node-1",
            type=NodeType.CODE,
            name="Test Node",
            status=NodeStatus.COMPLETED,
            attempt=1,
            start_time="2026-03-03T10:00:00Z",
            end_time="2026-03-03T10:01:00Z",
            duration=60.0,
            error=None,
            result_excerpt="Result: success",
            seq_context=1,
        )
        workflow = WorkflowSnapshot(
            run_id="task-123",
            status=NodeStatus.COMPLETED,
            nodes={"node-1": node},
            latest_seq=1,
            created_at="2026-03-03T10:00:00Z",
        )
        assert workflow.run_id == "task-123"
        assert workflow.latest_seq == 1
        assert "node-1" in workflow.nodes
        assert workflow.nodes["node-1"].result_excerpt == "Result: success"

    def test_inspect_snapshot_immutable(self) -> None:
        node = NodeSnapshot(
            node_id="node-1",
            type=NodeType.START,
            name="Start",
            status=NodeStatus.PENDING,
        )
        with pytest.raises(AttributeError):
            node.status = NodeStatus.COMPLETED
