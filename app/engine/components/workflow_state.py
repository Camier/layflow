"""
Workflow state persistence manager.

Handles saving and loading workflow execution state to/from Redis.
"""

import json
from typing import TYPE_CHECKING

from app.db.redis import redis

if TYPE_CHECKING:
    from app.engine.workflow_engine import WorkflowEngine


class WorkflowStateManager:
    """
    Manages workflow state persistence to Redis.

    Provides save/load functionality for workflow execution state,
    enabling workflow resumption after interruptions.
    """

    def __init__(self, engine: "WorkflowEngine"):
        """
        Initialize state manager.

        Args:
            engine: Reference to WorkflowEngine for state access
        """
        self.engine = engine

    async def save_state(self) -> None:
        """Save current execution state to Redis."""
        state = {
            "global_variables": self.engine.global_variables,
            "execution_status": self.engine.execution_status,
            "execution_stack": [n.node_id for n in self.engine.execution_stack],
            "loop_index": self.engine.loop_index,
            "context": self.engine.context,
            "skip_nodes": self.engine.skip_nodes,
            "nodes": self.engine.nodes,
            "edges": self.engine.edges,
        }
        redis_conn = await redis.get_task_connection()
        await redis_conn.setex(
            f"workflow:{self.engine.task_id}:state", 3600, json.dumps(state)
        )

    async def load_state(self) -> bool:
        """
        Load execution state from Redis.

        Returns:
            True if state was loaded successfully, False otherwise
        """
        redis_conn = await redis.get_task_connection()
        state = await redis_conn.get(f"workflow:{self.engine.task_id}:state")
        if state:
            state = json.loads(state)
            self.engine.global_variables = state["global_variables"]
            self.engine.execution_status = state["execution_status"]
            self.engine.loop_index = state["loop_index"]
            self.engine.context = state["context"]
            if self.engine._graph:
                nodes = [
                    self.engine._graph.get_node(nid) for nid in state["execution_stack"]
                ]
                self.engine.execution_stack = [n for n in nodes if n is not None]
            self.engine.skip_nodes = state["skip_nodes"]
            return True
        return False
