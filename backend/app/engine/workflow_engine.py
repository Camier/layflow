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
)
from ..core.config import settings

from .llm_service import WorkflowLLMService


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
        state = {
            "global_variables": self.global_variables,
            "execution_status": self.execution_status,
            "execution_stack": [n.node_id for n in self.execution_stack],
            "loop_index": self.loop_index,
            "context": self.context,
            "skip_nodes": self.skip_nodes,
            "nodes": self.nodes,  # 保存节点定义
            "edges": self.edges,  # 保存边定义
        }
        redis_conn = await redis.get_task_connection()
        await redis_conn.setex(
            f"workflow:{self.task_id}:state", 3600, json.dumps(state)
        )

    async def load_state(self):
        """从Redis加载执行状态"""
        redis_conn = await redis.get_task_connection()
        state = await redis_conn.get(f"workflow:{self.task_id}:state")
        if state:
            state = json.loads(state)
            self.global_variables = state["global_variables"]
            self.execution_status = state["execution_status"]
            self.loop_index = state["loop_index"]
            self.context = state["context"]
            if self._graph:
                nodes = [self._graph.get_node(nid) for nid in state["execution_stack"]]
                self.execution_stack = [n for n in nodes if n is not None]
            self.skip_nodes = state["skip_nodes"]
            return True
        return False

    async def _send_pause_event(self, node: TreeNode, chatInput: bool = False):
        redis_conn = await redis.get_task_connection()
        if chatInput and not self.breakpoints:
            status = "vlm_input"
        # input中断同时处于调试模式
        elif chatInput and self.breakpoints:
            status = "vlm_input_debug"
        else:
            status = "pause"
        await redis_conn.xadd(
            f"workflow:events:{self.task_id}",
            {
                "type": "node",
                "node": node.node_id,
                "status": status,
                "result": "",
                "error": "",
                "variables": json.dumps(self.global_variables),
                "create_time": str(beijing_time_now()),
            },
        )
        # 刷新过期时间
        pipeline = redis_conn.pipeline()
        pipeline.expire(f"workflow:{self.task_id}", 3600)
        pipeline.expire(f"workflow:{self.task_id}:nodes", 3600)
        pipeline.expire(f"workflow:events:{self.task_id}", 3600)
        await pipeline.execute()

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
        redis_conn = await redis.get_task_connection()
        pipeline = redis_conn.pipeline()
        pipeline.delete(f"workflow:{self.task_id}:nodes")
        for node_id, status in self.execution_status.items():
            node_status = {
                "status": "completed" if status else "pending",
                "running": False,
            }
            pipeline.hset(
                f"workflow:{self.task_id}:nodes", node_id, json.dumps(node_status)
            )
        await pipeline.execute()

    def safe_eval(self, expr: str, node_name: str, node_id: str) -> bool:
        """安全执行条件表达式

        SECURITY: Restricted builtins to prevent code injection attacks.
        Only safe types and operators are available in the eval context.
        """
        # 扫描表达式代码
        scan_result = self.scanner.scan_code(expr)
        if not scan_result["safe"]:
            raise ValueError(
                f"{node_id}:节点{node_name}: 不安全的表达式: {expr}, 问题: {scan_result['issues']}"
            )

        # 限制执行环境，仅允许访问context变量
        try:

            def _coerce_value(value):
                """Safely coerce string values to their appropriate types."""
                if isinstance(value, str):
                    if value == "":
                        return ""
                    # SECURITY: Do NOT use eval() here - it's a code injection risk
                    # Only parse literal values that are safe
                    value_lower = value.lower()
                    if value_lower == "true":
                        return True
                    elif value_lower == "false":
                        return False
                    elif value_lower == "null":
                        return None
                    # Try to parse as number (int or float)
                    try:
                        if "." in value:
                            return float(value)
                        return int(value)
                    except ValueError:
                        pass
                    # Return as string if no conversion applies
                    return value
                return value

            # SECURITY: Enable strict builtins restriction to prevent code injection
            # Only allows safe operations on provided variables
            return eval(
                expr,
                {"__builtins__": {}},  # SECURITY: Disable all built-in functions
                {
                    k: _coerce_value(v) for k, v in self.global_variables.items()
                },  # 暴露context到表达式
            )
        except Exception as e:
            raise ValueError(f"节点{node_name}: 表达式执行错误: {expr}, 错误: {str(e)}")

    async def handle_condition(self, node: TreeNode) -> List[TreeNode]:
        conditions = node.data.get("conditions", [])
        matched = []
        condition_child = []
        condition_pass = []
        child_pass = []
        for idx, cond in conditions.items():
            try:
                if self.safe_eval(cond, node.data["name"], node.node_id):
                    matched.append(int(idx))
                    condition_pass.append(str(idx))
            except Exception as e:
                raise ValueError(
                    f"{node.node_id}: 节点{node.data['name']}: 条件表达式错误: {cond} \n {e}"
                )

        if len(matched) == 0:
            logger.info(
                f"Workflow {self.task_id} -> node {node.node_id} ({node.data['name']}): "
                "no condition matched — branch dead-ends here"
            )

        for child in node.children:
            if child.condition in matched:
                condition_child.append(child)
                child_pass.append(str(child.condition))
            else:
                self.skip_nodes.append(child.node_id)

        if len(child_pass) == 0:
            result_connection_index = "No Connection Passed!"
        else:
            result_connection_index = "Passed Connection Index: " + " ".join(child_pass)
        if len(condition_pass) == 0:
            result_condition_index = ("No Condition Passed!",)
        else:
            result_condition_index = (
                "Passed Condition Index: " + " ".join(condition_pass),
            )
        self._record_context(
            node.node_id,
            {
                "result": result_connection_index,
                "condition_child": result_condition_index,
            },
        )

        return condition_child

    async def _set_loop_node_execution_status(
        self, node: TreeNode, status: bool = False
    ):
        self.execution_status[node.node_id] = status
        await self._update_node_status(node.node_id, status)
        for child in node.children:
            await self._set_loop_node_execution_status(child, status)

    async def handle_loop(self, node: TreeNode):
        if node.node_id not in self.loop_index:
            self.loop_index[node.node_id] = 0
        if len(node.loop_last) == 0:
            raise ValueError(
                f"{node.node_id}: 节点{node.data['name']}: 循环节点没有loop_next出口"
            )
        loop_type = node.data["loopType"]
        loop_info = node.loop_info
        if len(loop_info) != 1:
            raise ValueError(
                f"{node.node_id}: 节点{node.data['name']}: 循环节点只能有一个loop_body入口"
            )

        loop_node = loop_info[0]
        if loop_type == "count":
            maxCount = node.data["maxCount"]
            # while node.loop_index < int(maxCount):
            # 执行状态设为false保证可以循环
            if self.loop_index[node.node_id] < int(maxCount):
                await self._set_loop_node_execution_status(loop_node)
                await self.execute_workflow(loop_node)
            else:
                self.execution_status[node.node_id] = True
                await self._update_node_status(node.node_id, True)
                for child in node.children:
                    await self.execute_workflow(child)
                return

        elif loop_type == "condition":
            condition = node.data["condition"]
            should_continue = True
            if condition:
                should_continue = self.safe_eval(
                    condition, node.data["name"], node.node_id
                )

            if should_continue:
                if self.loop_index[node.node_id] < LOOP_LIMITS["condition"]:
                    await self._set_loop_node_execution_status(loop_node)
                    await self.execute_workflow(loop_node)
                    return
                raise ValueError(
                    f"{node.node_id}: 节点{node.data['name']}: 条件循环超过安全上限 {LOOP_LIMITS['condition']}"
                )

            logger.info(
                f"工作流 {self.task_id} ->节点 {node.node_id} 条件不满足，结束循环"
            )
            self.execution_status[node.node_id] = True
            await self._update_node_status(node.node_id, True)
            for child in node.children:
                await self.execute_workflow(child)
            return
        else:
            raise ValueError(f"{node.node_id}: 节点{node.data['name']}: 未知的循环类型")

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
                error_msg = f"{node.node_id}: Loop failed: {e}"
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
                error_msg = f"{node.node_id}: Condition evaluation failed: {e}"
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
                    f"{node.node_id}: 节点{node.data['name']}: Unknown node execution error"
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
                            f"{node.node_id}: 节点{node.data['name']}: VLM node failed: {error_msg}"
                        )
                    raise ValueError(
                        f"Node {node.node_id} failed and rolled back: {error_msg}"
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
        if self.task_id:
            redis_conn = await redis.get_task_connection()
            await redis_conn.hset(
                f"workflow:{self.task_id}:nodes", node_id, str(int(status))
            )
            # 添加类型标识
            # 发送事件到专用Stream
            if running:
                node_status = "running"
            else:
                node_status = str(int(status))
            await redis_conn.xadd(
                f"workflow:events:{self.task_id}",  # 使用新的事件流键
                {
                    "type": "node",
                    "node": node_id,
                    "status": node_status,
                    "result": json.dumps(self.context.get(node_id, "")),
                    "error": error,
                    "variables": json.dumps(self.global_variables),
                    "create_time": str(beijing_time_now()),
                },
            )
            # 刷新过期时间
            pipeline = redis_conn.pipeline()
            pipeline.expire(f"workflow:{self.task_id}", 3600)
            pipeline.expire(f"workflow:{self.task_id}:nodes", 3600)
            pipeline.expire(f"workflow:events:{self.task_id}", 3600)
            await pipeline.execute()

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
        if isinstance(value, str):
            raw = value.strip()
            if raw == "":
                return value
            lowered = raw.lower()
            if lowered == "true":
                return True
            if lowered == "false":
                return False
            try:
                return json.loads(raw)
            except Exception:
                pass
            try:
                # literal_eval is safe here: `raw` is engine-controlled output from
                # a sandbox-executed code node (post-marker text), never raw user input.
                return literal_eval(raw)
            except Exception:
                pass
            try:
                if "." in raw:
                    return float(raw)
                return int(raw)
            except Exception:
                return value
        return value

    def _apply_runtime_performance_profile(self, node: TreeNode) -> None:
        model_cfg = node.data.get("modelConfig")
        if not isinstance(model_cfg, dict):
            return

        heavy_raw = self.global_variables.get("perf_heavy_nodes", [])
        heavy_nodes: List[str] = []
        coerced_heavy = self._coerce_runtime_scalar(heavy_raw)
        if isinstance(coerced_heavy, list):
            heavy_nodes = [str(x) for x in coerced_heavy]

        heavy_len = self._coerce_runtime_scalar(
            self.global_variables.get("active_max_length_heavy", "")
        )
        default_len = self._coerce_runtime_scalar(
            self.global_variables.get("active_max_length_default", "")
        )

        if isinstance(heavy_len, int) and isinstance(default_len, int):
            if node.node_id in heavy_nodes:
                model_cfg["max_length"] = heavy_len
            else:
                model_cfg["max_length"] = default_len

        top_k = self._coerce_runtime_scalar(
            self.global_variables.get("active_top_k", "")
        )
        score_threshold = self._coerce_runtime_scalar(
            self.global_variables.get("active_score_threshold", "")
        )
        if isinstance(top_k, int):
            model_cfg["top_K"] = top_k
        if isinstance(score_threshold, (int, float)):
            model_cfg["score_threshold"] = score_threshold

        # KNOWN ISSUE: The RAG settings below are written to the global `settings` singleton,
        # which is problematic for concurrent headless runs (they would interfere with each other).
        #
        # The correct fix would be to store these in model_cfg and have chat_service.py read
        # them from model_config instead of settings. However, chat_service.py currently reads
        # these RAG settings directly from `settings` (see lines 310, 536, 559, etc. in
        # app/core/llm/chat_service.py), not from model_config.
        #
        # Moving to model_cfg would require coordinating changes to both files.
        # For now, this remains a singleton mutation issue that only affects concurrent runs.
        rag_mapping = {
            "rag_max_query_vecs": "active_rag_max_query_vecs",
            "rag_default_top_k": "active_rag_default_top_k",
            "rag_default_score_threshold": "active_rag_default_score_threshold",
            "rag_evidence_blocks_top_k": "active_rag_evidence_blocks_top_k",
            "rag_evidence_blocks_max_file_ids": "active_rag_evidence_blocks_max_file_ids",
            "rag_evidence_blocks_prompt_max_items": "active_rag_evidence_blocks_prompt_max_items",
            "rag_evidence_blocks_prompt_max_text_chars": "active_rag_evidence_blocks_prompt_max_text_chars",
            "rag_evidence_blocks_attach_images": "active_rag_evidence_blocks_attach_images",
            "rag_evidence_blocks_max_images": "active_rag_evidence_blocks_max_images",
        }
        for setting_key, var_key in rag_mapping.items():
            if var_key not in self.global_variables:
                continue
            parsed = self._coerce_runtime_scalar(self.global_variables.get(var_key))
            setattr(settings, setting_key, parsed)

    async def execute_node(self, node: TreeNode):
        if node.node_type == "code":
            # 执行代码节点
            code = node.data.get("code", "")

            inputs = self.global_variables  # get_node_inputs(node, context)

            try:
                # 1. 代码扫描
                scan_result = self.scanner.scan_code(code)
                if not scan_result["safe"]:
                    raise ValueError(
                        f"{node.node_id}: 节点{node.data['name']}: 代码安全扫描未通过: {scan_result['issues']}"
                    )

                # 2. 沙箱执行
                sandbox = await self._ensure_sandbox_started()
                result = await sandbox.execute(
                    code=code,
                    inputs=inputs,
                    pip=node.data.get("pip", None),
                    image_url=node.data.get("imageUrl", ""),
                    remove=node.data.get("remove", False),
                    timeout=node.data.get("timeout", 3600),
                )
                output = result["result"].split("####Global variable updated####")
                code_output = output[0]
                if len(output) > 1:
                    # Parse key/value updates printed after the marker.
                    #
                    # Previous logic assumed the first line was always empty and truncated on "\n\n",
                    # which caused real updates to be dropped depending on stdout/stderr formatting.
                    updates = {}
                    saw_assignment = False
                    for raw_line in output[1].splitlines():
                        line = raw_line.strip()
                        if not line:
                            # Allow leading blank line (common because marker is followed by "\n").
                            if not saw_assignment:
                                continue
                            # After assignments started, a blank line usually means we're done.
                            break
                        if " = " not in line:
                            # Stop once we've started reading assignments and hit non-assignment text
                            # (e.g. stderr/warnings/tracebacks).
                            if saw_assignment:
                                break
                            continue
                        key, value = line.split(" = ", 1)
                        key = key.strip()
                        if not key:
                            continue
                        updates[key] = self._coerce_runtime_scalar(value.strip())
                        saw_assignment = True
                    if updates:
                        self.global_variables.update(updates)
                self._record_context(node.node_id, {"result": code_output})
                return True
            except json.JSONDecodeError:
                raise ValueError(
                    f"{node.node_id}: 节点{node.data['name']}: 输出格式无效,非json格式"
                )  # HTTPException(status_code=400, detail="输出格式无效")
            except Exception as e:
                # If this is a docker ContainerError, surface stderr. Otherwise re-raise.
                stderr = getattr(e, "stderr", None)
                if stderr:
                    raise ValueError(
                        f"{node.node_id}: 节点{node.data['name']}: sandbox execution error: {stderr}"
                    )
                raise
        elif node.node_type == "vlm":
            self.supply_info = ""
            self._apply_runtime_performance_profile(node)
            # Handle pause case (engine-level orchestration)
            if node.data["isChatflowInput"] and not node.input_skip:
                self.execution_stack.append(node)
                await self._send_pause_event(node, True)
                self.break_workflow_get_input = True
                return False

            # Delegate to LLM service
            llm_service = WorkflowLLMService(str(self.task_id or ""), self.chatflow_id)
            result = await llm_service.execute_vlm_node(
                node=node,
                global_variables=self.global_variables,
                user_message=self.user_message,
                temp_db_id=self.temp_db_id,
                parent_id=self.parent_id,
                user_image_urls=self.user_image_urls,
                current_supply_info=self.supply_info,
                use_chat_history_parent_id=self.parent_id
                if node.data["useChatHistory"]
                else "",
            )

            if result.status == "paused":
                # Service detected pause (shouldn't happen since we handle it above)
                self.execution_stack.append(node)
                await self._send_pause_event(node, True)
                self.break_workflow_get_input = True
                return False
            elif result.status == "failed":
                self.execution_stack.clear()
                self.break_workflow = True
                self.break_workflow_get_input = False
                raise ValueError(
                    result.error
                    or f"{node.node_id}: 节点{node.data['name']}: VLM execution failed"
                )

            # Apply updates from service result
            if result.updates:
                self.global_variables.update(result.updates)
            if result.new_image_urls is not None:
                self.user_image_urls = result.new_image_urls
            self.supply_info = result.supply_info

            self._record_context(node.node_id, result.context_entry or {})
            return True
        else:
            return True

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
