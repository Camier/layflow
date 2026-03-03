#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.db.redis import redis


TERMINAL_WORKFLOW_STATUS = {"completed", "failed", "canceled", "cancelled"}
NODE_TERMINAL_STATUS = {"1", "completed", "failed", "skipped", "canceled", "cancelled"}


@dataclass
class NodeView:
    node_id: str
    node_type: str = "code"
    name: str = ""
    status: str = "pending"
    attempt: int = 0
    start_time: str | None = None
    end_time: str | None = None
    duration: float | None = None
    error: str | None = None
    result_excerpt: str | None = None
    seq_context: int | None = None


def _decode(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _truncate(value: Any, limit: int = 64) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _format_duration(start: str | None, end: str | None) -> float | None:
    start_dt = _parse_time(start)
    end_dt = _parse_time(end)
    if not start_dt or not end_dt:
        return None
    return max(0.0, (end_dt - start_dt).total_seconds())


def _render(snapshot: dict[str, Any]) -> str:
    columns = [
        "node_id",
        "status",
        "attempt",
        "duration",
        "error",
        "result",
        "seq",
    ]
    widths = {
        "node_id": 18,
        "status": 12,
        "attempt": 7,
        "duration": 9,
        "error": 20,
        "result": 28,
        "seq": 7,
    }
    term_width = shutil.get_terminal_size((120, 20)).columns

    header = (
        f"Workflow {snapshot['task_id']} | status={snapshot['workflow_status']} "
        f"| seq={snapshot['latest_seq']} | events={snapshot['event_count']}"
    )
    lines = [header, "-" * min(len(header), term_width)]

    table_header = " ".join(col.ljust(widths[col]) for col in columns)
    lines.append(table_header)
    lines.append("-" * min(len(table_header), term_width))

    for node in sorted(snapshot["nodes"].values(), key=lambda n: n["node_id"]):
        duration = ""
        if node.get("duration") is not None:
            duration = f"{node['duration']:.2f}s"
        row = {
            "node_id": _truncate(node.get("node_id", ""), widths["node_id"]),
            "status": _truncate(node.get("status", ""), widths["status"]),
            "attempt": str(node.get("attempt", 0)),
            "duration": duration,
            "error": _truncate(node.get("error", ""), widths["error"]),
            "result": _truncate(node.get("result_excerpt", ""), widths["result"]),
            "seq": str(node.get("seq_context", "") or ""),
        }
        lines.append(" ".join(row[c].ljust(widths[c]) for c in columns))
    return "\n".join(lines)


def _normalize_node_status(raw: str) -> str:
    value = raw.strip().lower()
    if value in {"1", "completed"}:
        return "completed"
    if value in {"0", "pending", ""}:
        return "pending"
    return value


async def _load_node_metadata(
    redis_conn: Any, task_id: str
) -> dict[str, dict[str, str]]:
    state_key = f"workflow:{task_id}:state"
    raw_state = await redis_conn.get(state_key)
    if not raw_state:
        return {}
    try:
        payload = json.loads(_decode(raw_state))
    except json.JSONDecodeError:
        return {}
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return {}
    metadata: dict[str, dict[str, str]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id", ""))
        if not node_id:
            continue
        raw_data = node.get("data")
        data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
        metadata[node_id] = {
            "type": str(node.get("type", "code") or "code"),
            "name": str(data.get("name", node_id)),
        }
    return metadata


def _apply_node_event(
    nodes: dict[str, NodeView],
    event_fields: dict[str, str],
    node_meta: dict[str, dict[str, str]],
) -> None:
    node_id = event_fields.get("node") or event_fields.get("node_id") or ""
    if not node_id:
        return

    if node_id not in nodes:
        meta = node_meta.get(node_id, {})
        nodes[node_id] = NodeView(
            node_id=node_id,
            node_type=meta.get("type", "code"),
            name=meta.get("name", node_id),
        )

    node = nodes[node_id]
    status = _normalize_node_status(event_fields.get("status", node.status))
    seq_raw = event_fields.get("_canonical_seq") or event_fields.get("seq")
    seq = int(seq_raw) if seq_raw and seq_raw.isdigit() else None
    node.seq_context = seq

    if status == "running":
        node.attempt += 1
        if node.start_time is None:
            node.start_time = event_fields.get("create_time")
    if status in NODE_TERMINAL_STATUS:
        node.end_time = event_fields.get("create_time")

    node.status = status
    node.error = _truncate(event_fields.get("error", ""), 80) or None
    node.result_excerpt = _truncate(event_fields.get("result", ""), 120) or None
    node.duration = _format_duration(node.start_time, node.end_time)


async def _build_snapshot(
    redis_conn: Any, task_id: str, from_seq: int = 0
) -> dict[str, Any]:
    workflow_key = f"workflow:{task_id}"
    nodes_key = f"workflow:{task_id}:nodes"
    events_key = f"workflow:events:{task_id}"

    workflow_raw = await redis_conn.hgetall(workflow_key)
    workflow_map = {_decode(k): _decode(v) for k, v in dict(workflow_raw).items()}
    workflow_status = workflow_map.get("status", "pending")

    node_meta = await _load_node_metadata(redis_conn, task_id)
    node_hash_raw = await redis_conn.hgetall(nodes_key)
    nodes: dict[str, NodeView] = {}
    for k, v in dict(node_hash_raw).items():
        node_id = _decode(k)
        status = _normalize_node_status(_decode(v))
        meta = node_meta.get(node_id, {})
        nodes[node_id] = NodeView(
            node_id=node_id,
            node_type=meta.get("type", "code"),
            name=meta.get("name", node_id),
            status=status,
        )

    events = await redis_conn.xrange(events_key)
    latest_seq = from_seq
    event_count = 0
    for _, fields in events:
        decoded = {_decode(k): _decode(v) for k, v in dict(fields).items()}
        if decoded.get("type") != "node":
            seq_raw = decoded.get("_canonical_seq") or decoded.get("seq")
            if seq_raw and seq_raw.isdigit():
                latest_seq = max(latest_seq, int(seq_raw))
            continue

        seq_raw = decoded.get("_canonical_seq") or decoded.get("seq")
        if seq_raw and seq_raw.isdigit():
            seq = int(seq_raw)
            latest_seq = max(latest_seq, seq)
            if seq <= from_seq:
                continue
        _apply_node_event(nodes, decoded, node_meta)
        event_count += 1

    return {
        "task_id": task_id,
        "workflow_status": workflow_status,
        "latest_seq": latest_seq,
        "event_count": event_count,
        "nodes": {node_id: vars(node) for node_id, node in nodes.items()},
    }


async def _live(task_id: str, poll_interval: float, from_seq: int) -> int:
    redis_conn = await redis.get_task_connection()
    last_seq = from_seq
    while True:
        snapshot = await _build_snapshot(redis_conn, task_id, from_seq=last_seq)
        last_seq = max(last_seq, snapshot["latest_seq"])

        output = _render(snapshot)
        if shutil.get_terminal_size((120, 20)).columns > 0:
            print("\x1b[2J\x1b[H" + output, end="\n", flush=True)
        else:
            print(output)

        if snapshot["workflow_status"].lower() in TERMINAL_WORKFLOW_STATUS:
            return 0
        await asyncio.sleep(poll_interval)


async def _replay(task_id: str, from_seq: int, step_delay: float) -> int:
    redis_conn = await redis.get_task_connection()
    events_key = f"workflow:events:{task_id}"
    all_events = await redis_conn.xrange(events_key)

    if not all_events:
        print(f"No events found for task_id={task_id}")
        return 1

    node_meta = await _load_node_metadata(redis_conn, task_id)
    nodes: dict[str, NodeView] = {}
    latest_seq = from_seq
    for _, fields in all_events:
        decoded = {_decode(k): _decode(v) for k, v in dict(fields).items()}
        seq_raw = decoded.get("_canonical_seq") or decoded.get("seq")
        seq = int(seq_raw) if seq_raw and seq_raw.isdigit() else 0
        if seq <= from_seq:
            continue
        latest_seq = max(latest_seq, seq)
        if decoded.get("type") == "node":
            _apply_node_event(nodes, decoded, node_meta)
        snapshot = {
            "task_id": task_id,
            "workflow_status": decoded.get("status", "running"),
            "latest_seq": latest_seq,
            "event_count": len(nodes),
            "nodes": {node_id: vars(node) for node_id, node in nodes.items()},
        }
        print("\x1b[2J\x1b[H" + _render(snapshot), end="\n", flush=True)
        await asyncio.sleep(step_delay)
    return 0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Workflow ASCII TUI (live/replay)")
    parser.add_argument("--task-id", required=True, help="Workflow task id")
    parser.add_argument(
        "--mode",
        choices=["live", "replay"],
        default="live",
        help="TUI mode",
    )
    parser.add_argument(
        "--from-seq",
        type=int,
        default=0,
        help="Start from sequence number (for reconnect/replay)",
    )
    parser.add_argument("--poll-interval", type=float, default=1.0)
    parser.add_argument("--step-delay", type=float, default=0.1)
    parser.add_argument(
        "--control",
        default="",
        help="Unsupported control action (pause/resume/cancel). TUI is read-only.",
    )
    return parser.parse_args()


async def _main_async() -> int:
    args = _parse_args()
    if args.control:
        print("read-only monitor: control actions are disabled in this TUI")
        return 2
    if args.mode == "live":
        return await _live(args.task_id, args.poll_interval, args.from_seq)
    return await _replay(args.task_id, args.from_seq, args.step_delay)


def main() -> int:
    return asyncio.run(_main_async())


if __name__ == "__main__":
    raise SystemExit(main())
