# workflow/workflow_engine.py
import asyncio
import json
from typing import Dict, List, Any, Optional
import uuid
from collections import deque
from ast import literal_eval

from ..db.redis import redis
from app.common.timezone import beijing_time_now
from .sandbox import CodeSandbox
from .code_scanner import CodeScanner
from .graph import TreeNode, WorkflowGraph
from ..core.logging import logger

# Import extracted components
from .components import (
    MAX_CONTEXT_ENTRIES,
    LOOP_LIMITS,
    CHECKPOINT_CONFIG,
    WorkflowCheckpointManager,
    WorkflowStateManager,
    RedisEventPublisher,
    ConditionHandler,
    LoopHandler,
    NodeExecutor,
)
from ..core.config import settings

from .llm_service import WorkflowLLMService

# Performance monitoring
from app.common.performance_monitoring import NodeTimingContext


class WorkflowEngine:
    def __init__(
        self,
        username: str,
        nodes: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        global_variables: Dict[str, Any],
        start_node: str = "node_start",
        task_id: Optional[str] = None,
        breakpoints: Optional[List[str]] = None,
        user_message: str = "",
        parent_id: str = "",
        temp_db_id: str = "",
        chatflow_id: str = "",
        docker_image_use: str = "python-sandbox:latest",
        need_save_image: str = "",
    ) -> None:
        self.nodes = nodes
        self.edges = edges
        self.start_node = start_node
        self.global_variables = global_variables
        self.context: Dict[str, Any] = {}
        self._total_context_entries = 0
        self._context_fifo: deque = deque()
        self.scanner = CodeScanner()
        self._graph: Optional[WorkflowGraph] = None
        graph_result = self.get_graph()
        self.execution_status = {node["id"]: False for node in self.nodes}
        self.sandbox: Optional[CodeSandbox] = None
        self._sandbox_entered: bool = False
        self.task_id = task_id
        self.breakpoints = set(breakpoints or [])
        root_node = graph_result[1]
        self.execution_stack: List[TreeNode] = (
            [root_node] if isinstance(root_node, TreeNode) else []
        )
        self.break_workflow = False
        self.break_workflow_get_input = False
        self.skip_nodes = []
        self.loop_index = {}
        self.user_message = user_message
        self.parent_id = parent_id
        self.temp_db_id = temp_db_id
        # Use task_id as fallback for chatflow_id (required for VLM node UserMessage validation)
        self.chatflow_id = (
            chatflow_id if chatflow_id else (task_id or str(uuid.uuid4()))
        )
        self.user_image_urls = []
        self.supply_info = ""  # mcp等工具调用产生的额外的llm输入信息
        self.docker_image_use = (
            "sandbox-" + username + "-" + docker_image_use
            if (docker_image_use and not docker_image_use == "python-sandbox:latest")
            else "python-sandbox:latest"
        )
        self.need_save_image = (
            "sandbox-" + username + "-" + need_save_image if need_save_image else ""
        )

        # Enhanced fault tolerance systems
        self.checkpoint_manager = WorkflowCheckpointManager(self.task_id or "", self)
        # QualityAssessmentEngine removed - unused, see scripts/archive/quality_assessment/

        # Extracted components (Phase 2C)
        self._state_manager = WorkflowStateManager(self)
        self._redis_publisher = RedisEventPublisher(self)
        self._condition_handler = ConditionHandler(self)
        self._loop_handler = LoopHandler(self)
        self._node_executor = NodeExecutor(self)

    async def __aenter__(self):
        # Sandbox is started lazily the first time we hit a code node.
        return self

    async def __aexit__(self, exc_type, exc, tb):
        # 退出上下文时清理资源
        if self.sandbox and self._sandbox_entered:
            if self.need_save_image and not self.sandbox.failed:
                new_image = await self.sandbox.commit(
                    self.need_save_image.split(":")[0],
                    self.need_save_image.split(":")[1],
                )
                redis_conn = await redis.get_task_connection()
                await redis_conn.xadd(
                    f"workflow:events:{self.task_id}",  # 使用新的事件流键
                    {
                        "type": "workflow",
                        "status": "dockering",
                        "result": new_image,
                        "error": "",
                        "create_time": str(beijing_time_now()),
                    },
                )
                # 清理沙箱
                await self.sandbox.__aexit__(exc_type, exc, tb)

        if self._graph:
            self._graph.clear()
            self._graph = None

    async def _ensure_sandbox_started(self) -> CodeSandbox:
        """Start the code sandbox on demand (only for code nodes).

        Creates a workspace directory for script execution.
        """
        if self.sandbox is None:
            self.sandbox = CodeSandbox()
            await self.sandbox.__aenter__()
            self._sandbox_entered = True
        return self.sandbox

    async def save_state(self):
        """保存当前执行状态到Redis"""
        await self._state_manager.save_state()

    async def load_state(self):
        """从Redis加载执行状态"""
        return await self._state_manager.load_state()

    async def _send_pause_event(self, node: TreeNode, chatInput: bool = False):
        await self._redis_publisher.send_pause_event(node, chatInput)

    def _record_context(self, node_id: str, entry: Dict[str, Any]) -> None:
        if node_id not in self.context:
            self.context[node_id] = []
        self.context[node_id].append(entry)
        self._total_context_entries += 1
        # Store a reference to the entry object itself (not a positional index) so
        # that eviction via list.remove() is stable regardless of earlier removals.
        self._context_fifo.append((node_id, entry))
        self._cleanup_context_if_needed()

    def _cleanup_context_if_needed(self):
        while self._total_context_entries > MAX_CONTEXT_ENTRIES and self._context_fifo:
            old_node_id, old_entry = self._context_fifo.popleft()
            if old_node_id in self.context:
                ctx_list = self.context[old_node_id]
                try:
                    ctx_list.remove(old_entry)
                    self._total_context_entries -= 1
                except ValueError:
                    # Entry was already removed (e.g. node context cleared externally);
                    # still decrement to keep the counter consistent.
                    self._total_context_entries -= 1
                if not ctx_list:
                    del self.context[old_node_id]

    def get_graph(self):
        try:
            self._graph = WorkflowGraph(self.nodes, self.edges, self.start_node)
            root = self._graph.root
            msg = "工作流验证通过"
            return (True, root, msg)
        except ValueError as e:
            msg = f"工作流验证失败: {str(e)}"
            return (False, [], msg)

    @property
    def graph(self) -> Optional[WorkflowGraph]:
        return self._graph

    async def _reconcile_redis_status(self) -> None:
        await self._redis_publisher.reconcile_redis_status()

    def safe_eval(self, expr: str, node_name: str, node_id: str) -> bool:
        """安全执行条件表达式

        SECURITY: Restricted builtins to prevent code injection attacks.
        Only safe types and operators are available in the eval context.
        """
        return self._condition_handler.safe_eval(expr, node_name, node_id)

    async def handle_condition(self, node: TreeNode) -> List[TreeNode]:
        return await self._condition_handler.handle_condition(node)

    async def _set_loop_node_execution_status(
        self, node: TreeNode, status: bool = False
    ):
        await self._loop_handler.set_loop_node_execution_status(node, status)

    async def handle_loop(self, node: TreeNode):
        await self._loop_handler.handle_loop(node)

    async def execute_workflow(self, node: TreeNode):
        """
        递归运行节点
        """
        logger.info(f"工作流 {self.task_id} 执行节点{node.node_id} 开始运行")
        await self.check_cancellation()

        if node.node_id not in self.execution_status:
            logger.error(f"工作流 {self.task_id} 找不到开始节点！")
            raise ValueError("'Start Node' no found!")

        if self.execution_status[node.node_id]:
            logger.info(f"工作流 {self.task_id} 节点 {node.node_id} 已经运行过了")
            return
        # 等待父节点执行完
        for parent in node.parents:
            if not self.execution_status[parent.node_id]:
                logger.debug(f"Node {node.node_id} waiting for parent {parent.node_id}")
                # Mark node as waiting due to incomplete parent
                self.execution_status[node.node_id] = False
                return

        # 检查condition的子节点是否不满足条件跳过
        if node.node_id in self.skip_nodes:
            self.execution_status[node.node_id] = True
            await self._update_node_status(node.node_id, True, running=False)
            for child in node.children:
                self.skip_nodes.append(child.node_id)
                await self.execute_workflow(child)
            if node.loop_parent:
                parent = node.loop_parent
                if node in parent.loop_last:
                    if all(
                        self.execution_status[last_loop_node.node_id]
                        for last_loop_node in parent.loop_last
                    ):
                        self.skip_nodes = [
                            node_id
                            for node_id in self.skip_nodes
                            if not any(
                                node_id == loop_child.node_id
                                for loop_child in parent.loop_children
                            )
                        ]
                        self.loop_index[parent.node_id] += 1

                        # Checkpoint after loop iteration completes
                        if CHECKPOINT_CONFIG["on_loop_complete"]:
                            await self.checkpoint_manager.save_checkpoint(
                                reason="loop_complete"
                            )

                        await self.execute_workflow(parent)
            return

        # 检查暂停点
        if node.node_id in self.breakpoints:
            if node.debug_skip:
                node.debug_skip = False
            else:
                self.execution_stack.append(node)
                await self._send_pause_event(node)
                self.break_workflow = True
                return

        await self._update_node_status(node.node_id, True, True)

        if node.node_type == "loop":
            try:
                await self.handle_loop(node)
            except Exception as e:
                error_msg = f"Loop Node '{node.node_id}' ({node.data['name']}): Execution failed: {e}"
                self.execution_status[node.node_id] = False
                await self._update_node_status(
                    node.node_id, False, running=False, error=error_msg
                )
                rollback_success = (
                    await self.checkpoint_manager.rollback_to_checkpoint()
                )
                if not rollback_success:
                    logger.error(f"Rollback failed for loop node {node.node_id}")
                raise
            if node.loop_parent:
                parent = node.loop_parent
                if node in parent.loop_last:
                    if all(
                        self.execution_status[last_loop_node.node_id]
                        for last_loop_node in parent.loop_last
                    ):
                        self.loop_index[node.node_id] = 0
                        self.loop_index[parent.node_id] += 1

                        if CHECKPOINT_CONFIG["on_loop_complete"]:
                            await self.checkpoint_manager.save_checkpoint(
                                reason="loop_complete"
                            )

                        self.skip_nodes = [
                            node_id
                            for node_id in self.skip_nodes
                            if not any(
                                node_id == loop_child.node_id
                                for loop_child in parent.loop_children
                            )
                        ]
                        await self.execute_workflow(parent)

        elif node.node_type == "condition":
            try:
                await self.handle_condition(node)
                self.execution_status[node.node_id] = True
                await self._update_node_status(node.node_id, True)

                if await self.checkpoint_manager.should_checkpoint(node, "condition"):
                    await self.checkpoint_manager.save_checkpoint(reason="gate")

                for child in node.children:
                    await self.execute_workflow(child)
            except Exception as e:
                error_msg = f"Condition Node '{node.node_id}' ({node.data['name']}): Evaluation failed: {e}"
                self.execution_status[node.node_id] = False
                await self._update_node_status(
                    node.node_id, False, running=False, error=error_msg
                )
                rollback_success = (
                    await self.checkpoint_manager.rollback_to_checkpoint()
                )
                if not rollback_success:
                    logger.error(f"Rollback failed for condition node {node.node_id}")
                raise
        else:
            # Create checkpoint before executing node for rollback capability
            await self.checkpoint_manager.save_checkpoint(reason="before_node")

            try:
                result = await self.execute_node(node)
                if not result:
                    return
                self.execution_status[node.node_id] = True
                await self._update_node_status(node.node_id, True)

                # Auto-checkpoint after key nodes
                if await self.checkpoint_manager.should_checkpoint(node, "node"):
                    await self.checkpoint_manager.save_checkpoint(reason="after_node")

            except Exception as e:
                error_msg = str(e) or (
                    f"Node '{node.node_id}' ({node.data['name']}): Unknown execution error occurred"
                )
                self.execution_status[node.node_id] = False
                await self._update_node_status(
                    node.node_id, False, running=False, error=error_msg
                )

                # Attempt rollback on error
                logger.error(
                    f"Workflow {self.task_id}: Node {node.node_id} failed: {error_msg}. "
                    f"Attempting rollback..."
                )
                rollback_success = (
                    await self.checkpoint_manager.rollback_to_checkpoint()
                )

                if rollback_success:
                    logger.info(f"Workflow {self.task_id}: Rollback successful")
                    await self._reconcile_redis_status()
                    redis_conn = await redis.get_task_connection()
                    await redis_conn.publish(
                        f"workflow:events:{self.task_id}",
                        json.dumps(
                            {
                                "type": "rollback",
                                "task_id": self.task_id,
                                "node_id": node.node_id,
                                "timestamp": str(beijing_time_now()),
                            }
                        ),
                    )
                    if node.node_type == "vlm":
                        self.execution_stack.clear()
                        self.break_workflow = True
                        raise ValueError(
                            f"VLM Node '{node.node_id}' ({node.data['name']}): Failed after rollback: {error_msg}"
                        )
                    raise ValueError(
                        f"Node '{node.node_id}' ({node.data['name']}): Failed execution and successfully rolled back: {error_msg}"
                    )
                else:
                    logger.error(f"Workflow {self.task_id}: Rollback failed")
                    raise

            await self._execute_children(node)
            if node.loop_parent:
                parent = node.loop_parent
                if node in parent.loop_last:
                    if all(
                        self.execution_status[last_loop_node.node_id]
                        for last_loop_node in parent.loop_last
                    ):
                        self.loop_index[parent.node_id] += 1

                        # Checkpoint after loop iteration completes
                        if CHECKPOINT_CONFIG["on_loop_complete"]:
                            await self.checkpoint_manager.save_checkpoint(
                                reason="loop_complete"
                            )

                        self.skip_nodes = [
                            node_id
                            for node_id in self.skip_nodes
                            if not any(
                                node_id == loop_child.node_id
                                for loop_child in parent.loop_children
                            )
                        ]
                        await self.execute_workflow(parent)

    async def _update_node_status(
        self, node_id: str, status: bool, running: bool = False, error: str = ""
    ):
        """更新Redis中节点状态"""
        await self._redis_publisher.update_node_status(node_id, status, running, error)

    async def _execute_children(self, node: TreeNode, max_parallel: int = 3):
        if not node.children:
            return
        semaphore = asyncio.Semaphore(max_parallel)

        async def _run_with_limit(child: TreeNode):
            async with semaphore:
                await self.execute_workflow(child)

        await asyncio.gather(*[_run_with_limit(c) for c in node.children])

    @staticmethod
    def _coerce_runtime_scalar(value: Any) -> Any:
        return NodeExecutor.coerce_runtime_scalar(value)

    def _apply_runtime_performance_profile(self, node: TreeNode) -> None:
        self._node_executor.apply_runtime_performance_profile(node)

    async def execute_node(self, node: TreeNode):
        return await self._node_executor.execute_node(node)

    async def start(self, debug_resume=False, input_resume=False):
        """迭代式执行方法"""
        run_times = len(self.execution_stack)
        for i in range(run_times):
            current_node = self.execution_stack.pop(0)
            if not isinstance(current_node, TreeNode):
                continue
            if debug_resume:
                current_node.debug_skip = True
            if input_resume:
                if current_node.node_id in self.breakpoints:
                    current_node.debug_skip = True
                current_node.input_skip = True
            await self.execute_workflow(current_node)

    async def check_cancellation(self):
        """检查取消状态"""
        redis_conn = await redis.get_task_connection()
        status = await redis_conn.hget(f"workflow:{self.task_id}:operator", "status")
        if status == b"canceling" or status == "canceling":
            logger.error("Workflow canceled by user！")
            await self.cleanup()
            raise ValueError("Workflow canceled")

    async def cleanup(self):
        """清理资源"""
        # 1. 清理沙箱工作目录
        if self.sandbox and self._sandbox_entered:
            await self.sandbox.__aexit__(None, None, None)
            self._sandbox_entered = False

        # 2. 更新Redis状态
        redis_conn = await redis.get_task_connection()
        await redis_conn.hset(
            f"workflow:{self.task_id}",
            mapping={"status": "canceled", "end_time": str(beijing_time_now())},
        )

        # 发送取消事件
        await redis_conn.xadd(
            f"workflow:events:{self.task_id}",
            {
                "type": "workflow",
                "status": "canceled",
                "result": "",
                "error": "Workflow canceled by user",
                "create_time": str(beijing_time_now()),
            },
        )

        # 3. 清理执行状态和图节点
        self.execution_stack.clear()
        self.skip_nodes.clear()
        if self._graph:
            self._graph.clear()
