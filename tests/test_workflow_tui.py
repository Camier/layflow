from tools.workflow_tui import (
    NodeView,
    _apply_node_event,
    _normalize_node_status,
    _render,
)


def test_tui_live_render_snapshot_has_columns():
    snapshot = {
        "task_id": "task-1",
        "workflow_status": "running",
        "latest_seq": 3,
        "event_count": 1,
        "nodes": {
            "node_a": {
                "node_id": "node_a",
                "node_type": "code",
                "name": "node_a",
                "status": "running",
                "attempt": 1,
                "duration": None,
                "error": None,
                "result_excerpt": "",
                "seq_context": 3,
            }
        },
    }

    rendered = _render(snapshot)
    assert "Workflow task-1" in rendered
    assert "node_id" in rendered
    assert "status" in rendered
    assert "node_a" in rendered


def test_tui_replay_apply_node_event_updates_attempt_and_seq():
    nodes: dict[str, NodeView] = {}
    node_meta = {"node_a": {"type": "code", "name": "A"}}

    _apply_node_event(
        nodes,
        {
            "type": "node",
            "node": "node_a",
            "status": "running",
            "create_time": "2026-03-03T08:00:00Z",
            "_canonical_seq": "5",
        },
        node_meta,
    )
    assert nodes["node_a"].attempt == 1
    assert nodes["node_a"].status == "running"
    assert nodes["node_a"].seq_context == 5

    _apply_node_event(
        nodes,
        {
            "type": "node",
            "node": "node_a",
            "status": "1",
            "create_time": "2026-03-03T08:00:02Z",
            "_canonical_seq": "6",
        },
        node_meta,
    )
    assert nodes["node_a"].status == "completed"
    assert nodes["node_a"].duration == 2.0


def test_normalize_node_status():
    assert _normalize_node_status("1") == "completed"
    assert _normalize_node_status("0") == "pending"
    assert _normalize_node_status("running") == "running"
