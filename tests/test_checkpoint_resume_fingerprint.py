from __future__ import annotations

import json
from typing import Any, cast

import pytest

from app.engine.components.checkpoint_manager import WorkflowCheckpointManager
from app.engine.graph import TreeNode
from app.engine.workflow_engine import WorkflowEngine


class InMemoryRedisConn:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.events: list[tuple[str, str]] = []

    async def setex(self, key: str, _ttl: int, value: str) -> None:
        self.kv[key] = value

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def zadd(self, key: str, mapping: dict[str, float]) -> None:
        bucket = self.zsets.setdefault(key, {})
        bucket.update(mapping)

    async def zrevrange(self, key: str, start: int, stop: int) -> list[str]:
        items = sorted(
            self.zsets.get(key, {}).items(),
            key=lambda item: item[1],
            reverse=True,
        )
        member_ids = [member for member, _score in items]
        resolved_stop = len(member_ids) - 1 if stop == -1 else stop
        return member_ids[start : resolved_stop + 1]

    async def zremrangebyrank(self, key: str, start: int, stop: int) -> None:
        items = sorted(self.zsets.get(key, {}).items(), key=lambda item: item[1])
        member_ids = [member for member, _score in items]
        resolved_stop = len(member_ids) + stop if stop < 0 else stop
        for member in member_ids[start : resolved_stop + 1]:
            self.zsets.get(key, {}).pop(member, None)

    async def publish(self, channel: str, message: str) -> int:
        self.events.append((channel, message))
        return 1

    async def hget(self, _key: str, _field: str) -> str | None:
        return None

    async def hset(self, key: str, *args, **kwargs) -> int:
        target = self.hashes.setdefault(key, {})
        if "mapping" in kwargs:
            mapping = kwargs["mapping"]
            for field, value in mapping.items():
                target[str(field)] = str(value)
            return len(mapping)
        if len(args) == 2:
            field, value = args
            target[str(field)] = str(value)
            return 1
        return 0

    async def xadd(self, _key: str, _data: dict[str, str]) -> str:
        return "1-0"


class RedisHarness:
    def __init__(self, conn: InMemoryRedisConn):
        self.conn = conn

    async def get_task_connection(self) -> InMemoryRedisConn:
        return self.conn


def _make_engine(task_id: str = "task-checkpoint") -> WorkflowEngine:
    nodes = [
        {"id": "node_start", "type": "start", "data": {"name": "Start"}},
        {"id": "node_code", "type": "code", "data": {"name": "Code", "code": "pass"}},
    ]
    edges = [{"source": "node_start", "target": "node_code"}]
    return WorkflowEngine(
        username="pytest",
        nodes=nodes,
        edges=edges,
        global_variables={},
        start_node="node_start",
        task_id=task_id,
    )


@pytest.fixture(autouse=True)
def clear_tree_node_singletons():
    yield
    instances = getattr(TreeNode, "_instances", None)
    if isinstance(instances, dict):
        instances.clear()
    else:
        getattr(cast(Any, TreeNode), "_instances", {}).clear()


@pytest.mark.asyncio
async def test_resume_rejects_mismatched_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = InMemoryRedisConn()
    harness = RedisHarness(conn)
    monkeypatch.setattr("app.engine.components.checkpoint_manager.redis", harness)

    engine = _make_engine("task-fingerprint-mismatch")
    manager = WorkflowCheckpointManager(engine.task_id or "", engine)

    checkpoint = await manager.save_checkpoint(reason="manual")
    checkpoint_id = str(checkpoint["checkpoint_id"])
    manager.workflow_fingerprint = "mismatched-fingerprint"

    loaded = await manager.load_checkpoint(checkpoint_id)
    assert loaded is False


@pytest.mark.asyncio
async def test_resume_targets_latest_valid_checkpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = InMemoryRedisConn()
    harness = RedisHarness(conn)
    monkeypatch.setattr("app.engine.components.checkpoint_manager.redis", harness)

    engine = _make_engine("task-latest-valid")
    manager = WorkflowCheckpointManager(engine.task_id or "", engine)

    valid_checkpoint = await manager.save_checkpoint(reason="manual")
    valid_id = str(valid_checkpoint["checkpoint_id"])

    mismatch_id = "task-latest-valid_manual-mismatch"
    mismatch_payload = dict(valid_checkpoint)
    mismatch_payload["checkpoint_id"] = mismatch_id
    mismatch_payload["fingerprint"] = "another-fingerprint"
    mismatch_payload["metadata"] = {
        **mismatch_payload["metadata"],
        "fingerprint": "another-fingerprint",
    }
    conn.kv[f"workflow:{engine.task_id}:checkpoint:{mismatch_id}"] = json.dumps(
        mismatch_payload
    )
    await conn.zadd(f"workflow:{engine.task_id}:checkpoints", {mismatch_id: 999.0})

    loaded = await manager.load_checkpoint()
    assert loaded is True
    assert manager.last_checkpoint_node == valid_checkpoint.get("node")
    assert valid_id != mismatch_id


@pytest.mark.asyncio
async def test_fail_fast_creates_resumable_checkpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = InMemoryRedisConn()
    harness = RedisHarness(conn)
    monkeypatch.setattr("app.engine.workflow_engine.redis", harness)
    monkeypatch.setattr("app.engine.components.redis_events.redis", harness)

    engine = _make_engine("task-fail-fast")
    node = TreeNode("node_code", "code", {"name": "Code", "code": "pass"})

    async def raising_execute_node(_node: TreeNode):
        raise RuntimeError("forced node failure")

    async def checkpoint_stub(reason: str = "manual") -> dict:
        return {
            "checkpoint_id": "cp-fail-fast-1",
            "trigger": reason,
            "fingerprint": "workflow-fingerprint",
            "seq": 1,
            "created_at": "2026-03-03T00:00:00",
        }

    monkeypatch.setattr(engine._node_executor, "execute_node", raising_execute_node)
    monkeypatch.setattr(engine.checkpoint_manager, "save_checkpoint", checkpoint_stub)

    with pytest.raises(ValueError, match="Fail-fast checkpoint recorded"):
        await engine.execute_workflow(node)

    assert engine.break_workflow is True
    assert len(engine.execution_stack) == 1
    assert engine.execution_stack[0].node_id == "node_code"
    assert conn.events
    _channel, payload = conn.events[-1]
    event = json.loads(payload)
    assert event["type"] == "fail_fast"
    assert event["checkpoint_id"] == "cp-fail-fast-1"
