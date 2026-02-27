"""
Loop handler for workflow iteration logic.

Handles count-based and condition-based loop execution.
"""

# Reference documentation for node types: https://github.com/liweiphys/layra/tree/main/docs/docs/work-flow/nodes
#
# Node Types Supported:
# - loop: Iterate execution based on count or condition predicates
#
# For detailed node specifications, see external documentation.

from typing import TYPE_CHECKING

from app.core.logging import logger
from app.engine.components.constants import LOOP_LIMITS

# Performance monitoring
from app.common.performance_monitoring import NodeTimingContext
from app.common.prometheus_metrics import loop_iterations

if TYPE_CHECKING:
    from app.engine.graph import TreeNode
    from app.engine.workflow_engine import WorkflowEngine


class LoopHandler:
    """
    Handles loop execution for workflow nodes.

    Supports count-based and condition-based loops with safety limits.
    """

    def __init__(self, engine: "WorkflowEngine"):
        """
        Initialize loop handler.

        Args:
            engine: Reference to WorkflowEngine for state access
        """
        self.engine = engine

    async def set_loop_node_execution_status(
        self, node: "TreeNode", status: bool = False
    ) -> None:
        """
        Recursively set execution status for loop node and its children.

        Args:
            node: The node to update
            status: The status to set
        """
        self.engine.execution_status[node.node_id] = status
        await self.engine._update_node_status(node.node_id, status)
        for child in node.children:
            await self.set_loop_node_execution_status(child, status)

    async def handle_loop(self, node: "TreeNode") -> None:
        """
        Handle loop node execution logic.

        Supports count-based and condition-based loops.

        Args:
            node: The loop node to process

        Raises:
            ValueError: If loop configuration is invalid or safety limit exceeded
        """
        with NodeTimingContext("loop") as timer:
            result = await self._handle_loop_inner(node)
            timer.record_success()
            return result

    async def _handle_loop_inner(self, node: "TreeNode") -> None:
        if node.node_id not in self.engine.loop_index:
            self.engine.loop_index[node.node_id] = 0
        if len(node.loop_last) == 0:
            raise ValueError(
                f"Loop Node '{node.node_id}' ({node.data['name']}): Loop has no exit path defined"
            )
        loop_type = node.data["loopType"]
        loop_info = node.loop_info
        if len(loop_info) != 1:
            raise ValueError(
                f"Loop Node '{node.node_id}' ({node.data['name']}): Loop can only have one body entry, found {len(loop_info)}"
            )

        loop_node = loop_info[0]
        if loop_type == "count":
            max_count = node.data["maxCount"]
            # Set execution status to false to enable looping
            if self.engine.loop_index[node.node_id] < int(max_count):
                # Record loop iteration
                loop_iterations.labels(node_id=node.node_id).inc()
                await self.set_loop_node_execution_status(loop_node)
                await self.engine.execute_workflow(loop_node)
            else:
                self.engine.execution_status[node.node_id] = True
                await self.engine._update_node_status(node.node_id, True)
                for child in node.children:
                    await self.engine.execute_workflow(child)
                return

        elif loop_type == "condition":
            condition = node.data["condition"]
            should_continue = True
            if condition:
                should_continue = self.engine.safe_eval(
                    condition, node.data["name"], node.node_id
                )

            if should_continue:
                if self.engine.loop_index[node.node_id] < LOOP_LIMITS["condition"]:
                    # Record loop iteration
                    loop_iterations.labels(node_id=node.node_id).inc()
                    await self.set_loop_node_execution_status(loop_node)
                    await self.engine.execute_workflow(loop_node)
                    return
                raise ValueError(
                    f"Loop Node '{node.node_id}' ({node.data['name']}): "
                    f"Condition loop exceeded safety limit of {LOOP_LIMITS['condition']} iterations"
                )

            logger.info(
                f"Workflow {self.engine.task_id} -> Node {node.node_id} "
                "condition not met, ending loop"
            )
            self.engine.execution_status[node.node_id] = True
            await self.engine._update_node_status(node.node_id, True)
            for child in node.children:
                await self.engine.execute_workflow(child)
            return
        else:
            raise ValueError(
                f"Loop Node '{node.node_id}' ({node.data['name']}): Unsupported loop type '{loop_type}' - expected 'count' or 'condition'"
            )
