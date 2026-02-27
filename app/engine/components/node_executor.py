"""
Node executor for workflow node execution.

Handles execution of code and VLM nodes with runtime configuration.
"""


# Reference documentation for node types: https://github.com/liweiphys/layra/tree/main/docs/docs/work-flow/nodes
#
# Node Types Supported:
# - code: Execute Python code in sandboxed environment
# - vlm: Execute Vision Language Model prompts with LLM integration
# - condition: Evaluate boolean expressions to determine execution paths
# - loop: Iterate execution based on count or condition predicates
# - start/end: Workflow entry/exit points
#
# For detailed node specifications, see external documentation.







import json
from ast import literal_eval
from typing import TYPE_CHECKING, Any

from app.core.logging import logger
from app.core.config import settings
from app.engine.llm_service import WorkflowLLMService

# Performance monitoring
from app.common.performance_monitoring import timed_node_execution, NodeTimingContext

if TYPE_CHECKING:
    from app.engine.graph import TreeNode
    from app.engine.workflow_engine import WorkflowEngine


class NodeExecutor:
    """
    Executes workflow nodes (code and VLM types).

    Handles sandbox execution for code nodes and LLM service integration for VLM nodes.
    """

    def __init__(self, engine: "WorkflowEngine"):
        """
        Initialize node executor.

        Args:
            engine: Reference to WorkflowEngine for state access
        """
        self.engine = engine

    @staticmethod
    def coerce_runtime_scalar(value: Any) -> Any:
        """
        Coerce string values to appropriate runtime types.

        Attempts to parse JSON, then literal_eval, then numeric types.

        Args:
            value: Value to coerce

        Returns:
            Coerced value
        """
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

    def apply_runtime_performance_profile(self, node: "TreeNode") -> None:
        """
        Apply runtime performance profile to node's model configuration.

        Reads performance-related global variables and applies them to the node.

        Args:
            node: The node to configure
        """
        model_cfg = node.data.get("modelConfig")
        if not isinstance(model_cfg, dict):
            return

        heavy_raw = self.engine.global_variables.get("perf_heavy_nodes", [])
        heavy_nodes = []
        coerced_heavy = self.coerce_runtime_scalar(heavy_raw)
        if isinstance(coerced_heavy, list):
            heavy_nodes = [str(x) for x in coerced_heavy]

        heavy_len = self.coerce_runtime_scalar(
            self.engine.global_variables.get("active_max_length_heavy", "")
        )
        default_len = self.coerce_runtime_scalar(
            self.engine.global_variables.get("active_max_length_default", "")
        )

        if isinstance(heavy_len, int) and isinstance(default_len, int):
            if node.node_id in heavy_nodes:
                model_cfg["max_length"] = heavy_len
            else:
                model_cfg["max_length"] = default_len

        top_k = self.coerce_runtime_scalar(
            self.engine.global_variables.get("active_top_k", "")
        )
        score_threshold = self.coerce_runtime_scalar(
            self.engine.global_variables.get("active_score_threshold", "")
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
            if var_key not in self.engine.global_variables:
                continue
            parsed = self.coerce_runtime_scalar(
                self.engine.global_variables.get(var_key)
            )
            setattr(settings, setting_key, parsed)

    async def execute_node(self, node: "TreeNode") -> bool:
        """
        Execute a workflow node.

        Handles code nodes (sandbox execution) and VLM nodes (LLM service).

        Args:
            node: The node to execute

        Returns:
            True if execution succeeded, False if paused

        Raises:
            ValueError: If node execution fails
        """
        with NodeTimingContext(node.node_type) as timer:
            result = await self._execute_node_inner(node, timer)
            return result

    async def _execute_node_inner(self, node: "TreeNode", timer) -> bool:
        if node.node_type == "code":
            # Execute code node
            code = node.data.get("code", "")

            inputs = self.engine.global_variables

            try:
                # 1. Code scanning
                scan_result = self.engine.scanner.scan_code(code)
                if not scan_result["safe"]:
                    raise ValueError(
                        f"Code Node '{node.node_id}' ({node.data['name']}): Security scan failed - blocked patterns detected: {scan_result['issues']}"
                    )

                # 2. Sandbox execution
                sandbox = await self.engine._ensure_sandbox_started()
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
                        updates[key] = self.coerce_runtime_scalar(value.strip())
                        saw_assignment = True
                    if updates:
                        self.engine.global_variables.update(updates)
                self.engine._record_context(node.node_id, {"result": code_output})
                timer.record_success()
                return True
            except json.JSONDecodeError:
                raise ValueError(
                    f"Code Node '{node.node_id}' ({node.data['name']}): Invalid JSON output format in global variable updates"
                )
            except Exception as e:
                # If this is a docker ContainerError, surface stderr. Otherwise re-raise.
                stderr = getattr(e, "stderr", None)
                if stderr:
                    raise ValueError(
                        f"Code Node '{node.node_id}' ({node.data['name']}): "
                        f"Sandbox execution failed with error: {stderr}"
                    )
                raise
        elif node.node_type == "vlm":
            self.engine.supply_info = ""
            self.apply_runtime_performance_profile(node)
            # Handle pause case (engine-level orchestration)
            if node.data["isChatflowInput"] and not node.input_skip:
                self.engine.execution_stack.append(node)
                await self.engine._send_pause_event(node, True)
                self.engine.break_workflow_get_input = True
                return False

            # Delegate to LLM service
            llm_service = WorkflowLLMService(
                str(self.engine.task_id or ""), self.engine.chatflow_id
            )
            result = await llm_service.execute_vlm_node(
                node=node,
                global_variables=self.engine.global_variables,
                user_message=self.engine.user_message,
                temp_db_id=self.engine.temp_db_id,
                parent_id=self.engine.parent_id,
                user_image_urls=self.engine.user_image_urls,
                current_supply_info=self.engine.supply_info,
                use_chat_history_parent_id=self.engine.parent_id
                if node.data["useChatHistory"]
                else "",
            )

            if result.status == "paused":
                # Service detected pause (shouldn't happen since we handle it above)
                self.engine.execution_stack.append(node)
                await self.engine._send_pause_event(node, True)
                self.engine.break_workflow_get_input = True
                return False
            elif result.status == "failed":
                self.engine.execution_stack.clear()
                self.engine.break_workflow = True
                self.engine.break_workflow_get_input = False
                raise ValueError(
                    result.error
                    or f"VLM Node '{node.node_id}' ({node.data['name']}): Execution failed - no error details provided"
                )

            # Apply updates from service result
            if result.updates:
                self.engine.global_variables.update(result.updates)
            if result.new_image_urls is not None:
                self.engine.user_image_urls = result.new_image_urls
            self.engine.supply_info = result.supply_info

            self.engine._record_context(node.node_id, result.context_entry or {})
            timer.record_success()
            timer.record_success()
            return True
        else:
            timer.record_success()
            return True
