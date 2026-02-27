"""
Workflow engine components.

This package contains reusable components extracted from monolithic
workflow engine, providing better separation of concerns and testability.
"""

# Use relative imports for package consistency
from .constants import (
    MAX_CONTEXT_SIZE,
    MAX_CONTEXT_ENTRIES,
    LOOP_LIMITS,
    CHECKPOINT_CONFIG,
)

# NOTE: QualityAssessmentEngine was archived to scripts/archive/quality_assessment/
# The workflow_engine.py has its own local implementation that is used instead.
# from .quality_assessment import QualityAssessmentEngine  # ARCHIVED

from .checkpoint_manager import WorkflowCheckpointManager
from .llm_client import LLMClient
from .workflow_state import WorkflowStateManager
from .redis_events import RedisEventPublisher
from .condition_handler import ConditionHandler
from .loop_handler import LoopHandler
from .node_executor import NodeExecutor

__all__ = [
    # Constants
    "MAX_CONTEXT_SIZE",
    "MAX_CONTEXT_ENTRIES",
    "LOOP_LIMITS",
    "CHECKPOINT_CONFIG",
    # Components
    # "QualityAssessmentEngine",  # ARCHIVED - using local implementation in workflow_engine.py
    "WorkflowCheckpointManager",
    "LLMClient",
    # Extracted components (Phase 2C)
    "WorkflowStateManager",
    "RedisEventPublisher",
    "ConditionHandler",
    "LoopHandler",
    "NodeExecutor",
]
