from __future__ import annotations

from pathlib import Path

import pytest

from app.engine.graph import TreeNode
from app.engine.workflow_engine import WorkflowEngine


def _make_engine(
    *,
    nodes: list[dict] | None = None,
    edges: list[dict] | None = None,
    start_node: str = "node_start",
    global_variables: dict | None = None,
) -> WorkflowEngine:
    if nodes is None:
        nodes = [{"id": "node_start", "type": "start", "data": {"name": "Start"}}]
    if edges is None:
        edges = []
    if global_variables is None:
        global_variables = {}

    return WorkflowEngine(
        username="pytest",
        nodes=nodes,
        edges=edges,
        global_variables=global_variables,
        start_node=start_node,
        task_id="task-pytest",
    )


def _canonical_template_path() -> Path:
    repo_root = Path(__file__).resolve().parents[1]
    candidates = [
        repo_root
        / "app"
        / "workflow_assets"
        / "templates"
        / "workflow_v5_CONFIGURED_FIXED_SANITIZED.json",
        repo_root
        / "app"
        / "engine"
        / "templates"
        / "workflow_v5_CONFIGURED_FIXED_SANITIZED.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


@pytest.fixture(autouse=True)
def clear_tree_node_singletons():
    yield


def test_safe_eval_coerces_literal_types_from_global_variables() -> None:
    engine = _make_engine(global_variables={"x": "2", "ready": "true", "n": "null"})

    assert (
        engine.safe_eval(
            "x > 1 and ready is True and n is None",
            node_name="condition-node",
            node_id="node-cond",
        )
        is True
    )


def test_safe_eval_rejects_unsafe_expressions() -> None:
    engine = _make_engine(global_variables={})

    with pytest.raises(ValueError, match="Unsafe expression rejected"):
        engine.safe_eval(
            "__import__('os')",
            node_name="condition-node",
            node_id="node-cond",
        )


def test_get_graph_returns_failure_tuple_for_invalid_references() -> None:
    engine = _make_engine(
        nodes=[{"id": "start", "type": "start", "data": {"name": "Start"}}],
        edges=[{"source": "start", "target": "missing-node"}],
        start_node="start",
    )

    ok, root, message = engine.get_graph()
    assert ok is False
    assert root == []
    assert "工作流验证失败" in message


def test_safe_eval_wraps_runtime_expression_errors() -> None:
    engine = _make_engine(global_variables={"x": "0"})

    with pytest.raises(ValueError, match="Expression evaluation failed"):
        engine.safe_eval(
            "1 / x > 0",
            node_name="condition-node",
            node_id="node-cond",
        )


def test_engine_uses_task_id_as_chatflow_fallback() -> None:
    engine = _make_engine()
    assert engine.task_id == "task-pytest"
    assert engine.chatflow_id == "task-pytest"


@pytest.mark.asyncio
async def test_execute_node_returns_true_for_unknown_node_types() -> None:
    engine = _make_engine()
    node = TreeNode("noop", "custom", {"name": "Noop"})

    assert await engine.execute_node(node) is True


@pytest.mark.asyncio
async def test_execute_node_code_raises_when_scanner_blocks_code() -> None:
    engine = _make_engine()
    node = TreeNode(
        "code-unsafe",
        "code",
        {"name": "Unsafe Code", "code": "import os\nos.system('whoami')"},
    )

    with pytest.raises(ValueError, match="Security scan failed"):
        await engine.execute_node(node)


def test_engine_prefixes_non_default_docker_image_name() -> None:
    engine = WorkflowEngine(
        username="alice",
        nodes=[{"id": "node_start", "type": "start", "data": {"name": "Start"}}],
        edges=[],
        global_variables={},
        start_node="node_start",
        task_id="task-pytest",
        docker_image_use="python-sandbox-custom:1.0",
    )
    assert engine.docker_image_use == "sandbox-alice-python-sandbox-custom:1.0"


# === Tests from workflow audit consolidation ===


def test_graph_simple_dag_valid() -> None:
    """A simple DAG with start -> code -> vlm should be valid."""
    from app.engine.graph import WorkflowGraph

    nodes = [
        {"id": "n0", "type": "start", "data": {"name": "Start"}},
        {"id": "n1", "type": "code", "data": {"name": "Process", "code": "pass"}},
        {
            "id": "n2",
            "type": "vlm",
            "data": {
                "name": "LLM",
                "modelConfig": {"model_name": "test", "model_url": "http://test"},
            },
        },
    ]
    edges = [
        {"source": "n0", "target": "n1"},
        {"source": "n1", "target": "n2"},
    ]

    graph = WorkflowGraph(nodes=nodes, edges=edges, start_node="n0")
    assert graph is not None
    assert graph.get_node("n0") is not None
    assert graph.get_node("n1") is not None
    assert graph.get_node("n2") is not None
    graph.clear()


def test_graph_cycle_detection() -> None:
    """Graph with cycle should raise ValueError."""
    from app.engine.graph import WorkflowGraph

    nodes = [
        {"id": "n0", "type": "start", "data": {"name": "Start"}},
        {"id": "n1", "type": "code", "data": {"name": "A", "code": "pass"}},
        {"id": "n2", "type": "code", "data": {"name": "B", "code": "pass"}},
    ]
    edges = [
        {"source": "n0", "target": "n1"},
        {"source": "n1", "target": "n2"},
        {"source": "n2", "target": "n1"},  # Cycle
    ]

    with pytest.raises(ValueError, match="cycle|Cycle"):
        WorkflowGraph(nodes=nodes, edges=edges, start_node="n0")


def test_vlm_node_minimal() -> None:
    """VLM node builds without modelConfig."""
    from app.engine.graph import WorkflowGraph

    nodes = [
        {"id": "n0", "type": "start", "data": {"name": "Start"}},
        {"id": "n1", "type": "vlm", "data": {"name": "LLM"}},
    ]
    edges = [{"source": "n0", "target": "n1"}]
    graph = WorkflowGraph(nodes=nodes, edges=edges, start_node="n0")
    assert graph is not None
    graph.clear()


def test_loop_node_minimal() -> None:
    """Loop node builds without loopType."""
    from app.engine.graph import WorkflowGraph

    nodes = [
        {"id": "n0", "type": "start", "data": {"name": "Start"}},
        {"id": "n1", "type": "loop", "data": {"name": "Loop"}},
    ]
    edges = [{"source": "n0", "target": "n1"}]
    graph = WorkflowGraph(nodes=nodes, edges=edges, start_node="n0")
    assert graph is not None
    graph.clear()


def test_condition_node_minimal() -> None:
    """Condition node builds without conditions."""
    from app.engine.graph import WorkflowGraph

    nodes = [
        {"id": "n0", "type": "start", "data": {"name": "Start"}},
        {"id": "n1", "type": "condition", "data": {"name": "Gate"}},
    ]
    edges = [{"source": "n0", "target": "n1"}]
    graph = WorkflowGraph(nodes=nodes, edges=edges, start_node="n0")
    assert graph is not None
    graph.clear()


def test_template_loads() -> None:
    """Canonical template loads as valid JSON with nodes/edges."""
    import json
    template_path = _canonical_template_path()

    with open(template_path) as f:
        workflow = json.load(f)
    assert "nodes" in workflow
    assert "edges" in workflow


def test_template_graph_valid() -> None:
    """Canonical template creates valid DAG."""
    import json
    from app.engine.graph import WorkflowGraph

    template_path = _canonical_template_path()

    with open(template_path) as f:
        workflow = json.load(f)
    graph = WorkflowGraph(
        nodes=workflow["nodes"],
        edges=workflow["edges"],
        start_node=workflow["start_node"],
    )
    assert graph is not None
    graph.clear()


def test_context_fifo_eviction_removes_correct_entry() -> None:
    from app.engine.components.constants import MAX_CONTEXT_ENTRIES

    engine = _make_engine()

    first_entry: dict = {"result": "first"}
    second_entry: dict = {"result": "second"}
    engine._record_context("n1", first_entry)
    engine._record_context("n1", second_entry)

    assert engine._total_context_entries == 2
    assert engine.context["n1"] == [first_entry, second_entry]

    engine._total_context_entries = MAX_CONTEXT_ENTRIES + 1
    engine._cleanup_context_if_needed()

    assert first_entry not in engine.context.get("n1", [])
    assert second_entry in engine.context.get("n1", [])
    assert engine._total_context_entries == MAX_CONTEXT_ENTRIES


def test_context_fifo_eviction_handles_already_removed_entry() -> None:
    from app.engine.components.constants import MAX_CONTEXT_ENTRIES

    engine = _make_engine()

    entry: dict = {"result": "gone"}
    engine._record_context("n1", entry)
    engine.context["n1"].remove(entry)

    engine._total_context_entries = MAX_CONTEXT_ENTRIES + 1
    engine._cleanup_context_if_needed()

    assert engine._total_context_entries == MAX_CONTEXT_ENTRIES


@pytest.mark.asyncio
async def test_handle_condition_no_match_emits_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    engine = _make_engine(global_variables={"x": "0"})
    node = TreeNode(
        "cond-no-match",
        "condition",
        {"name": "Gate", "conditions": {"0": "x > 100"}},
    )

    with caplog.at_level(logging.INFO):
        result = await engine.handle_condition(node)

    assert result == []
    assert any("no condition matched" in r.message for r in caplog.records)
