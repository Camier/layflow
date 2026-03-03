from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


def _load_states_module():
    repo_root = Path(__file__).resolve().parents[1]
    module_path = repo_root / "app" / "engine" / "canonical" / "states.py"
    spec = spec_from_file_location("engine_canonical_states", module_path)
    assert spec and spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_states = _load_states_module()
RunState = _states.RunState
NodeState = _states.NodeState
reduce_run_state = _states.reduce_run_state
reduce_node_state = _states.reduce_node_state
validate_run_transition = _states.validate_run_transition
validate_node_transition = _states.validate_node_transition


def test_run_state_enum_uses_canonical_string_values() -> None:
    assert RunState.RUN_PENDING.value == "RUN_PENDING"
    assert RunState.RUN_SCHEDULED.value == "RUN_SCHEDULED"
    assert RunState.RUN_RUNNING.value == "RUN_RUNNING"
    assert RunState.RUN_WAITING_INPUT.value == "RUN_WAITING_INPUT"
    assert RunState.RUN_PAUSED.value == "RUN_PAUSED"
    assert RunState.RUN_CANCELLING.value == "RUN_CANCELLING"
    assert RunState.RUN_CANCELLED.value == "RUN_CANCELLED"
    assert RunState.RUN_FAILED.value == "RUN_FAILED"
    assert RunState.RUN_COMPLETED.value == "RUN_COMPLETED"


def test_node_state_enum_uses_canonical_string_values() -> None:
    assert NodeState.NODE_PENDING.value == "NODE_PENDING"
    assert NodeState.NODE_RUNNING.value == "NODE_RUNNING"
    assert NodeState.NODE_PAUSED.value == "NODE_PAUSED"
    assert NodeState.NODE_SKIPPED.value == "NODE_SKIPPED"
    assert NodeState.NODE_SUCCEEDED.value == "NODE_SUCCEEDED"
    assert NodeState.NODE_RETRYING.value == "NODE_RETRYING"
    assert NodeState.NODE_FAILED.value == "NODE_FAILED"


def test_reduce_run_state_accepts_valid_transition() -> None:
    assert (
        reduce_run_state(RunState.RUN_PENDING, RunState.RUN_SCHEDULED)
        == RunState.RUN_SCHEDULED
    )
    assert (
        reduce_run_state(RunState.RUN_RUNNING, RunState.RUN_WAITING_INPUT)
        == RunState.RUN_WAITING_INPUT
    )
    assert (
        reduce_run_state(RunState.RUN_CANCELLING, RunState.RUN_CANCELLED)
        == RunState.RUN_CANCELLED
    )


def test_reduce_node_state_accepts_valid_transition() -> None:
    assert (
        reduce_node_state(NodeState.NODE_PENDING, NodeState.NODE_RUNNING)
        == NodeState.NODE_RUNNING
    )
    assert (
        reduce_node_state(NodeState.NODE_RUNNING, NodeState.NODE_RETRYING)
        == NodeState.NODE_RETRYING
    )
    assert (
        reduce_node_state(NodeState.NODE_RETRYING, NodeState.NODE_SUCCEEDED)
        == NodeState.NODE_SUCCEEDED
    )


def test_reducer_rejects_invalid_run_transition() -> None:
    with pytest.raises(ValueError, match="Invalid run state transition"):
        reduce_run_state(RunState.RUN_PENDING, RunState.RUN_COMPLETED)


def test_reducer_rejects_invalid_node_transition() -> None:
    with pytest.raises(ValueError, match="Invalid node state transition"):
        reduce_node_state(NodeState.NODE_PENDING, NodeState.NODE_SUCCEEDED)


def test_validate_helpers_return_booleans() -> None:
    assert validate_run_transition(RunState.RUN_RUNNING, RunState.RUN_PAUSED) is True
    assert (
        validate_run_transition(RunState.RUN_COMPLETED, RunState.RUN_RUNNING) is False
    )

    assert (
        validate_node_transition(NodeState.NODE_RUNNING, NodeState.NODE_FAILED) is True
    )
    assert (
        validate_node_transition(NodeState.NODE_FAILED, NodeState.NODE_RUNNING) is False
    )
