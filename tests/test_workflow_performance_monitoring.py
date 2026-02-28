"""
Tests for workflow performance monitoring enhancements.
"""

import pytest
import asyncio

from app.engine.graph import TreeNode
from app.engine.workflow_engine import WorkflowEngine
from app.engine.components.node_executor import NodeExecutor
from app.engine.components.condition_handler import ConditionHandler
from app.engine.components.loop_handler import LoopHandler


def _make_engine(
    *,
    nodes=None,
    edges=None,
    start_node="node_start",
    global_variables=None,
):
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


@pytest.fixture(autouse=True)
def clear_tree_node_singletons():
    yield


class TestEnhancedErrorMessages:
    """Test enhanced error messages in workflow components."""

    def test_code_node_security_scan_error_improved_message(self):
        """Test that code node security scan errors have improved messages."""
        engine = _make_engine()
        node = TreeNode(
            "test-code-node",
            "code",
            {"name": "Test Code Node", "code": "import os\nos.system('whoami')"},
        )

        # Test the direct method call to avoid complex setup
        try:
            # This will trigger the security scan error
            asyncio.run(engine.execute_node(node))
            assert False, "Expected ValueError to be raised"
        except ValueError as e:
            error_message = str(e)
            # Check that the error message is improved
            assert "Code Node 'test-code-node' (Test Code Node)" in error_message
            assert "Security scan failed" in error_message

    def test_condition_node_evaluation_error_improved_message(self):
        """Test that condition node evaluation errors have improved messages."""
        engine = _make_engine()
        handler = ConditionHandler(engine)
        node = TreeNode(
            "test-condition",
            "condition",
            {"name": "Test Condition", "conditions": {"0": "undefined_var > 5"}},
        )

        try:
            asyncio.run(handler.handle_condition(node))
            assert False, "Expected ValueError to be raised"
        except ValueError as e:
            error_message = str(e)
            # Check that the error message is improved
            assert "Condition Node 'test-condition' (Test Condition)" in error_message
            assert "Failed to evaluate condition" in error_message

    def test_loop_node_configuration_error_improved_message(self):
        """Test that loop node configuration errors have improved messages."""
        engine = _make_engine()
        handler = LoopHandler(engine)
        node = TreeNode(
            "test-loop",
            "loop",
            {"name": "Test Loop", "loopType": "invalid_type"},
        )
        # Add placeholder loop_last to avoid other validation errors
        node.loop_last = [TreeNode("placeholder", "code", {"name": "Placeholder"})]
        node.loop_info = [TreeNode("placeholder-body", "code", {"name": "Placeholder Body"})]

        try:
            asyncio.run(handler.handle_loop(node))
            assert False, "Expected ValueError to be raised"
        except ValueError as e:
            error_message = str(e)
            # Check that the error message is improved
            assert "Loop Node 'test-loop' (Test Loop)" in error_message
            assert "Unsupported loop type" in error_message
            assert "invalid_type" in error_message


class TestDocumentationReferences:
    """Test that documentation references are properly included."""

    def test_node_executor_has_documentation_reference(self):
        """Test that node executor includes documentation reference."""
        # Read the node executor file and check for documentation reference
        with open(
            "/LAB/@thesis/layflow/app/engine/components/node_executor.py", "r"
        ) as f:
            content = f.read()

        assert (
            "https://github.com/liweiphys/layra/tree/main/docs/docs/work-flow/nodes"
            in content
        )
        assert "Node Types Supported:" in content

    def test_condition_handler_has_documentation_reference(self):
        """Test that condition handler includes documentation reference."""
        # Read the condition handler file and check for documentation reference
        with open(
            "/LAB/@thesis/layflow/app/engine/components/condition_handler.py", "r"
        ) as f:
            content = f.read()

        assert (
            "https://github.com/liweiphys/layra/tree/main/docs/docs/work-flow/nodes"
            in content
        )

    def test_loop_handler_has_documentation_reference(self):
        """Test that loop handler includes documentation reference."""
        # Read the loop handler file and check for documentation reference
        with open(
            "/LAB/@thesis/layflow/app/engine/components/loop_handler.py", "r"
        ) as f:
            content = f.read()

        assert (
            "https://github.com/liweiphys/layra/tree/main/docs/docs/work-flow/nodes"
            in content
        )


if __name__ == "__main__":
    pytest.main([__file__])
