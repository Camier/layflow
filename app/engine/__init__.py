"""Workflow execution engine.

This package provides the DAG-based workflow runtime with:
    - workflow_engine.py: Core orchestrator (WorkflowEngine class)
    - graph.py: DAG structure (TreeNode, WorkflowGraph)
    - sandbox.py: Docker-based code execution (CodeSandbox)
    - code_scanner.py: Security scanning for code nodes
    - llm_service.py: LLM node execution service
    - mcp_tools.py: MCP tool integration
    - rag_adapter.py: RAG retrieval adapter for workflows
    - components/: Extracted handlers (state, events, condition, loop, node)

Usage:
    from app.engine.workflow_engine import WorkflowEngine
    from app.engine.graph import TreeNode, WorkflowGraph
    from app.engine.components import WorkflowStateManager, ConditionHandler
"""

from app.engine.graph import TreeNode, WorkflowGraph
from app.engine.components import (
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

__all__ = [
    # Core classes
    "TreeNode",
    "WorkflowGraph",
    # Constants
    "MAX_CONTEXT_ENTRIES",
    "LOOP_LIMITS",
    "CHECKPOINT_CONFIG",
    # Components
    "WorkflowCheckpointManager",
    "WorkflowStateManager",
    "RedisEventPublisher",
    "ConditionHandler",
    "LoopHandler",
    "NodeExecutor",
]
