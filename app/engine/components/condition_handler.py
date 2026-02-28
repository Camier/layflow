"""
Condition handler for workflow branching logic.

Handles safe evaluation of condition expressions and branch selection.
"""

# Reference documentation for node types: https://github.com/liweiphys/layra/tree/main/docs/docs/work-flow/nodes
#
# Node Types Supported:
# - condition: Evaluate boolean expressions to determine execution paths
#
# For detailed node specifications, see external documentation.

from typing import TYPE_CHECKING, List
import json

from app.core.logging import logger

# Performance monitoring
from app.common.performance_monitoring import NodeTimingContext
if TYPE_CHECKING:
    from app.engine.graph import TreeNode
    from app.engine.workflow_engine import WorkflowEngine


class ConditionHandler:
    """
    Handles condition evaluation and branch selection for workflow nodes.

    Provides safe expression evaluation with restricted builtins to prevent
    code injection attacks.
    """

    def __init__(self, engine: "WorkflowEngine"):
        """
        Initialize condition handler.

        Args:
            engine: Reference to WorkflowEngine for state access
        """
        self.engine = engine

    def safe_eval(self, expr: str, node_name: str, node_id: str) -> bool:
        """
        Safely evaluate a condition expression.

        SECURITY: Restricted builtins to prevent code injection attacks.
        Only safe types and operators are available in the eval context.

        Args:
            expr: Expression to evaluate
            node_name: Name of the node (for error messages)
            node_id: ID of the node (for error messages)

        Returns:
            Boolean result of expression evaluation

        Raises:
            ValueError: If expression is unsafe or evaluation fails
        """
        # Scan expression code
        scan_result = self.engine.scanner.scan_code(expr)
        if not scan_result["safe"]:
            raise ValueError(
                f"Condition Node '{node_id}' ({node_name}): "
                f"Unsafe expression rejected: {expr}, issues: {scan_result['issues']}"
            )

        # Restricted execution environment, only allow access to context variables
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
            # Allow len() for list/dict length checks in conditions
            
            import json as _json
            
            def _safe_get(obj, key, default=None):
                """Safely get attribute/key from dict-like or JSON string objects."""
                # Parse JSON strings to dict
                if isinstance(obj, str):
                    try:
                        obj = _json.loads(obj)
                    except (json.JSONDecodeError, ValueError):
                        return default
                
                if isinstance(obj, dict):
                    return obj.get(key, default)
                return default
            
            def _safe_len(obj):
                """Get length of list/dict, parsing JSON strings if needed."""
                if isinstance(obj, str):
                    try:
                        obj = _json.loads(obj)
                    except (json.JSONDecodeError, ValueError):
                        return 0
                if isinstance(obj, (list, dict, str)):
                    return len(obj)
                return 0
            
            return eval(
                expr,
                {"__builtins__": {"len": _safe_len}},  # SECURITY: Only safe len() allowed
                {
                    k: _coerce_value(v) for k, v in self.engine.global_variables.items()
                },  # Expose context to expression
            )
        except Exception as e:
            raise ValueError(
                f"Condition Node '{node_id}' ({node_name}): "
                f"Expression evaluation failed: {expr}, error: {str(e)}"
            )

    async def handle_condition(self, node: "TreeNode") -> List["TreeNode"]:
        """
        Handle condition node branching logic.

        Evaluates all conditions and returns child nodes that match.

        Args:
            node: The condition node to process

        Returns:
            List of child nodes whose conditions matched
        """
        with NodeTimingContext("condition") as timer:
            result = await self._handle_condition_inner(node)
            timer.record_success()
            return result

    async def _handle_condition_inner(self, node: "TreeNode") -> List["TreeNode"]:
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
                    f"Condition Node '{node.node_id}' ({node.data['name']}): "
                    f"Failed to evaluate condition #{idx}: {cond}\n{e}"
                )

        if len(matched) == 0:
            logger.info(
                f"Workflow {self.engine.task_id} -> node {node.node_id} "
                f"({node.data['name']}): no condition matched - branch dead-ends here"
            )

        for child in node.children:
            if child.condition in matched:
                condition_child.append(child)
                child_pass.append(str(child.condition))
            else:
                self.engine.skip_nodes.append(child.node_id)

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
        self.engine._record_context(
            node.node_id,
            {
                "result": result_connection_index,
                "condition_child": result_condition_index,
            },
        )

        return condition_child
