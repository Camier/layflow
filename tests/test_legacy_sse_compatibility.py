from app.engine.canonical.events import create_node_event, create_workflow_event


def test_legacy_sse_compatibility_node_event_shape():
    event = create_node_event(
        node_id="node_a",
        status="running",
        result={"ok": True},
        error="",
        variables={"k": "v"},
        seq=1,
        source="engine",
    )
    legacy = event.to_legacy()

    assert legacy["type"] == "node"
    assert "node" in legacy
    assert "status" in legacy
    assert "result" in legacy
    assert "error" in legacy
    assert "variables" in legacy
    assert "create_time" in legacy


def test_legacy_sse_compatibility_workflow_event_shape():
    event = create_workflow_event(
        status="completed",
        result={"context": {"a": 1}},
        error="",
        seq=2,
        source="queue",
    )
    legacy = event.to_legacy()

    assert legacy["type"] == "workflow"
    assert legacy["status"] == "completed"
    assert "result" in legacy
    assert "error" in legacy
    assert "create_time" in legacy
