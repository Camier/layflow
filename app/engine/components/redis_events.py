"""
Redis event publisher for workflow status updates.

Handles publishing workflow events and node status updates to Redis streams.
"""

import json
from typing import TYPE_CHECKING

from app.db.redis import redis
from app.common.timezone import beijing_time_now

if TYPE_CHECKING:
    from app.engine.graph import TreeNode
    from app.engine.workflow_engine import WorkflowEngine


class RedisEventPublisher:
    """
    Publishes workflow events and status updates to Redis.

    Manages Redis streams for workflow events and node status tracking.
    """

    def __init__(self, engine: "WorkflowEngine"):
        """
        Initialize event publisher.

        Args:
            engine: Reference to WorkflowEngine for state access
        """
        self.engine = engine

    async def send_pause_event(
        self, node: "TreeNode", chat_input: bool = False
    ) -> None:
        """
        Send a pause event for a workflow node.

        Args:
            node: The node that triggered the pause
            chat_input: Whether this is a chat input pause
        """
        redis_conn = await redis.get_task_connection()
        if chat_input and not self.engine.breakpoints:
            status = "vlm_input"
        elif chat_input and self.engine.breakpoints:
            status = "vlm_input_debug"
        else:
            status = "pause"
        await redis_conn.xadd(
            f"workflow:events:{self.engine.task_id}",
            {
                "type": "node",
                "node": node.node_id,
                "status": status,
                "result": "",
                "error": "",
                "variables": json.dumps(self.engine.global_variables),
                "create_time": str(beijing_time_now()),
            },
        )
        # Refresh expiry times
        pipeline = redis_conn.pipeline()
        pipeline.expire(f"workflow:{self.engine.task_id}", 3600)
        pipeline.expire(f"workflow:{self.engine.task_id}:nodes", 3600)
        pipeline.expire(f"workflow:events:{self.engine.task_id}", 3600)
        await pipeline.execute()

    async def update_node_status(
        self, node_id: str, status: bool, running: bool = False, error: str = ""
    ) -> None:
        """
        Update node status in Redis.

        Args:
            node_id: ID of the node to update
            status: Completion status (True = completed)
            running: Whether the node is currently running
            error: Error message if any
        """
        if not self.engine.task_id:
            return

        redis_conn = await redis.get_task_connection()
        await redis_conn.hset(
            f"workflow:{self.engine.task_id}:nodes", node_id, str(int(status))
        )
        # Send event to dedicated stream
        if running:
            node_status = "running"
        else:
            node_status = str(int(status))
        await redis_conn.xadd(
            f"workflow:events:{self.engine.task_id}",
            {
                "type": "node",
                "node": node_id,
                "status": node_status,
                "result": json.dumps(self.engine.context.get(node_id, "")),
                "error": error,
                "variables": json.dumps(self.engine.global_variables),
                "create_time": str(beijing_time_now()),
            },
        )
        # Refresh expiry times
        pipeline = redis_conn.pipeline()
        pipeline.expire(f"workflow:{self.engine.task_id}", 3600)
        pipeline.expire(f"workflow:{self.engine.task_id}:nodes", 3600)
        pipeline.expire(f"workflow:events:{self.engine.task_id}", 3600)
        await pipeline.execute()

    async def reconcile_redis_status(self) -> None:
        """Reconcile Redis status with current execution state."""
        redis_conn = await redis.get_task_connection()
        pipeline = redis_conn.pipeline()
        pipeline.delete(f"workflow:{self.engine.task_id}:nodes")
        for node_id, status in self.engine.execution_status.items():
            node_status = {
                "status": "completed" if status else "pending",
                "running": False,
            }
            pipeline.hset(
                f"workflow:{self.engine.task_id}:nodes",
                node_id,
                json.dumps(node_status),
            )
        await pipeline.execute()
