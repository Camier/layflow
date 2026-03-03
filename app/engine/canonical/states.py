from __future__ import annotations

from enum import Enum
from typing import Final, Literal, TypeAlias


class RunState(str, Enum):
    RUN_PENDING = "RUN_PENDING"
    RUN_SCHEDULED = "RUN_SCHEDULED"
    RUN_RUNNING = "RUN_RUNNING"
    RUN_WAITING_INPUT = "RUN_WAITING_INPUT"
    RUN_PAUSED = "RUN_PAUSED"
    RUN_CANCELLING = "RUN_CANCELLING"
    RUN_CANCELLED = "RUN_CANCELLED"
    RUN_FAILED = "RUN_FAILED"
    RUN_COMPLETED = "RUN_COMPLETED"


class NodeState(str, Enum):
    NODE_PENDING = "NODE_PENDING"
    NODE_RUNNING = "NODE_RUNNING"
    NODE_PAUSED = "NODE_PAUSED"
    NODE_SKIPPED = "NODE_SKIPPED"
    NODE_SUCCEEDED = "NODE_SUCCEEDED"
    NODE_RETRYING = "NODE_RETRYING"
    NODE_FAILED = "NODE_FAILED"


RunStateLiteral: TypeAlias = Literal[
    "RUN_PENDING",
    "RUN_SCHEDULED",
    "RUN_RUNNING",
    "RUN_WAITING_INPUT",
    "RUN_PAUSED",
    "RUN_CANCELLING",
    "RUN_CANCELLED",
    "RUN_FAILED",
    "RUN_COMPLETED",
]

NodeStateLiteral: TypeAlias = Literal[
    "NODE_PENDING",
    "NODE_RUNNING",
    "NODE_PAUSED",
    "NODE_SKIPPED",
    "NODE_SUCCEEDED",
    "NODE_RETRYING",
    "NODE_FAILED",
]

RunStateLike: TypeAlias = RunState | RunStateLiteral
NodeStateLike: TypeAlias = NodeState | NodeStateLiteral

RUN_STATE_TRANSITIONS: Final[dict[RunState, frozenset[RunState]]] = {
    RunState.RUN_PENDING: frozenset(
        {
            RunState.RUN_SCHEDULED,
            RunState.RUN_CANCELLING,
        }
    ),
    RunState.RUN_SCHEDULED: frozenset(
        {
            RunState.RUN_RUNNING,
            RunState.RUN_CANCELLING,
        }
    ),
    RunState.RUN_RUNNING: frozenset(
        {
            RunState.RUN_WAITING_INPUT,
            RunState.RUN_PAUSED,
            RunState.RUN_CANCELLING,
            RunState.RUN_FAILED,
            RunState.RUN_COMPLETED,
        }
    ),
    RunState.RUN_WAITING_INPUT: frozenset(
        {
            RunState.RUN_RUNNING,
            RunState.RUN_PAUSED,
            RunState.RUN_CANCELLING,
            RunState.RUN_FAILED,
        }
    ),
    RunState.RUN_PAUSED: frozenset(
        {
            RunState.RUN_RUNNING,
            RunState.RUN_CANCELLING,
            RunState.RUN_FAILED,
        }
    ),
    RunState.RUN_CANCELLING: frozenset(
        {
            RunState.RUN_CANCELLED,
            RunState.RUN_FAILED,
        }
    ),
    RunState.RUN_CANCELLED: frozenset(),
    RunState.RUN_FAILED: frozenset(),
    RunState.RUN_COMPLETED: frozenset(),
}

NODE_STATE_TRANSITIONS: Final[dict[NodeState, frozenset[NodeState]]] = {
    NodeState.NODE_PENDING: frozenset(
        {
            NodeState.NODE_RUNNING,
            NodeState.NODE_SKIPPED,
        }
    ),
    NodeState.NODE_RUNNING: frozenset(
        {
            NodeState.NODE_PAUSED,
            NodeState.NODE_SUCCEEDED,
            NodeState.NODE_RETRYING,
            NodeState.NODE_FAILED,
        }
    ),
    NodeState.NODE_PAUSED: frozenset(
        {
            NodeState.NODE_RUNNING,
            NodeState.NODE_FAILED,
        }
    ),
    NodeState.NODE_SKIPPED: frozenset(),
    NodeState.NODE_SUCCEEDED: frozenset(),
    NodeState.NODE_RETRYING: frozenset(
        {
            NodeState.NODE_RUNNING,
            NodeState.NODE_SUCCEEDED,
            NodeState.NODE_FAILED,
        }
    ),
    NodeState.NODE_FAILED: frozenset(),
}


def as_run_state(value: RunStateLike) -> RunState:
    return value if isinstance(value, RunState) else RunState(value)


def as_node_state(value: NodeStateLike) -> NodeState:
    return value if isinstance(value, NodeState) else NodeState(value)


def validate_run_transition(current: RunStateLike, target: RunStateLike) -> bool:
    current_state = as_run_state(current)
    target_state = as_run_state(target)
    if current_state == target_state:
        return True
    return target_state in RUN_STATE_TRANSITIONS[current_state]


def validate_node_transition(current: NodeStateLike, target: NodeStateLike) -> bool:
    current_state = as_node_state(current)
    target_state = as_node_state(target)
    if current_state == target_state:
        return True
    return target_state in NODE_STATE_TRANSITIONS[current_state]


def reduce_run_state(current: RunStateLike, target: RunStateLike) -> RunState:
    current_state = as_run_state(current)
    target_state = as_run_state(target)
    if validate_run_transition(current_state, target_state):
        return target_state
    raise ValueError(
        f"Invalid run state transition: {current_state.value} -> {target_state.value}"
    )


def reduce_node_state(current: NodeStateLike, target: NodeStateLike) -> NodeState:
    current_state = as_node_state(current)
    target_state = as_node_state(target)
    if validate_node_transition(current_state, target_state):
        return target_state
    raise ValueError(
        f"Invalid node state transition: {current_state.value} -> {target_state.value}"
    )
