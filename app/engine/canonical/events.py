"""Canonical event envelope for workflow execution."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from app.common.timezone import beijing_time_now


EVENT_TYPE_NODE = "node"
EVENT_TYPE_WORKFLOW = "workflow"
EVENT_TYPE_AI_CHUNK = "ai_chunk"
EVENT_TYPE_MCP = "mcp"

VALID_EVENT_TYPES = frozenset(
    [
        EVENT_TYPE_NODE,
        EVENT_TYPE_WORKFLOW,
        EVENT_TYPE_AI_CHUNK,
        EVENT_TYPE_MCP,
    ]
)


@dataclass
class CanonicalEvent:
    """
    Canonical event envelope for workflow execution events.

    Legacy fields are preserved via to_legacy() for backward compatibility.

    Fields:
        event_id: Unique identifier for this event (UUID v4)
        seq: Sequence number within the workflow execution
        type: Event type (node, workflow, ai_chunk, mcp)
        source: Source component (engine, llm, mcp, etc.)
        attempt: Retry attempt number (0 for initial attempt)
        ts: Timestamp of event creation
        payload: Event-specific data as a dictionary
    """

    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    seq: int = 0
    type: str = EVENT_TYPE_NODE
    source: str = "engine"
    attempt: int = 0
    ts: datetime = field(default_factory=beijing_time_now)
    payload: dict[str, Any] = field(default_factory=dict)
    task_id: Optional[str] = None
    node_id: Optional[str] = None

    def __post_init__(self):
        if self.type not in VALID_EVENT_TYPES:
            raise ValueError(
                f"Invalid event type: {self.type}. Valid types: {VALID_EVENT_TYPES}"
            )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "event_id": self.event_id,
            "seq": self.seq,
            "type": self.type,
            "source": self.source,
            "attempt": self.attempt,
            "ts": str(self.ts),
            "payload": self.payload,
        }
        if self.task_id is not None:
            result["task_id"] = self.task_id
        if self.node_id is not None:
            result["node_id"] = self.node_id
        return result

    def to_legacy(self) -> dict[str, Any]:
        """
        Convert canonical event to legacy format for backward compatibility.

        Legacy field mapping by type:
        - node: node, status, result, error, variables, create_time
        - workflow: status, result, error, create_time
        - ai_chunk: node_id, message_id, data, create_time
        - mcp: node_id, message_id, data, create_time
        """
        legacy = {
            "type": self.type,
            "create_time": str(self.ts),
        }

        if self.type == EVENT_TYPE_NODE:
            payload = self.payload
            legacy["node"] = self.node_id or payload.get("node_id", "")
            legacy["status"] = payload.get("status", "")
            legacy["result"] = payload.get("result", "")
            legacy["error"] = payload.get("error", "")
            legacy["variables"] = payload.get("variables", "")
        elif self.type == EVENT_TYPE_WORKFLOW:
            payload = self.payload
            legacy["status"] = payload.get("status", "")
            legacy["result"] = payload.get("result", "")
            legacy["error"] = payload.get("error", "")
        elif self.type in (EVENT_TYPE_AI_CHUNK, EVENT_TYPE_MCP):
            payload = self.payload
            legacy["node_id"] = self.node_id or payload.get("node_id", "")
            legacy["message_id"] = payload.get("message_id", "")
            legacy["data"] = payload.get("data", "")

        return legacy

    def to_redis_fields(self) -> dict[str, str]:
        """
        Convert to Redis stream fields format.

        Returns both canonical and legacy fields for maximum compatibility.
        All values are converted to strings for Redis stream storage.
        """
        canonical = self.to_dict()
        legacy = self.to_legacy()
        result = {}

        for key, value in legacy.items():
            if isinstance(value, (dict, list)):
                result[key] = json.dumps(value)
            elif value is None:
                result[key] = ""
            else:
                result[key] = str(value)

        result["_canonical_event_id"] = canonical["event_id"]
        result["_canonical_seq"] = str(canonical["seq"])
        result["_canonical_source"] = canonical["source"]
        result["_canonical_attempt"] = str(canonical["attempt"])
        result["_canonical_ts"] = canonical["ts"]
        result["_canonical_payload"] = json.dumps(canonical["payload"])

        return result

    @classmethod
    def from_legacy(
        cls,
        legacy: dict[str, Any],
        seq: int = 0,
        source: str = "engine",
        attempt: int = 0,
    ) -> "CanonicalEvent":
        event_type = legacy.get("type", EVENT_TYPE_NODE)
        create_time = legacy.get("create_time")

        ts = beijing_time_now()
        if create_time:
            try:
                if isinstance(create_time, str):
                    ts = datetime.fromisoformat(create_time.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                pass

        payload = {}
        node_id = None

        if event_type == EVENT_TYPE_NODE:
            node_id = legacy.get("node")
            payload = {
                "node_id": legacy.get("node", ""),
                "status": legacy.get("status", ""),
                "result": legacy.get("result", ""),
                "error": legacy.get("error", ""),
                "variables": legacy.get("variables", ""),
            }
        elif event_type == EVENT_TYPE_WORKFLOW:
            payload = {
                "status": legacy.get("status", ""),
                "result": legacy.get("result", ""),
                "error": legacy.get("error", ""),
            }
        elif event_type in (EVENT_TYPE_AI_CHUNK, EVENT_TYPE_MCP):
            node_id = legacy.get("node_id")
            payload = {
                "node_id": legacy.get("node_id", ""),
                "message_id": legacy.get("message_id", ""),
                "data": legacy.get("data", ""),
            }

        return cls(
            event_id=str(uuid.uuid4()),
            seq=seq,
            type=event_type,
            source=source,
            attempt=attempt,
            ts=ts,
            payload=payload,
            node_id=node_id,
        )


def create_node_event(
    node_id: str,
    status: str,
    result: Any = "",
    error: str = "",
    variables: Optional[dict] = None,
    seq: int = 0,
    source: str = "engine",
    attempt: int = 0,
    task_id: Optional[str] = None,
) -> CanonicalEvent:
    return CanonicalEvent(
        seq=seq,
        type=EVENT_TYPE_NODE,
        source=source,
        attempt=attempt,
        payload={
            "node_id": node_id,
            "status": status,
            "result": json.dumps(result)
            if isinstance(result, (dict, list))
            else str(result),
            "error": error,
            "variables": json.dumps(variables) if variables else "",
        },
        node_id=node_id,
        task_id=task_id,
    )


def create_workflow_event(
    status: str,
    result: Any = "",
    error: str = "",
    seq: int = 0,
    source: str = "engine",
    attempt: int = 0,
    task_id: Optional[str] = None,
) -> CanonicalEvent:
    return CanonicalEvent(
        seq=seq,
        type=EVENT_TYPE_WORKFLOW,
        source=source,
        attempt=attempt,
        payload={
            "status": status,
            "result": json.dumps(result)
            if isinstance(result, (dict, list))
            else str(result),
            "error": error,
        },
        task_id=task_id,
    )


def create_ai_chunk_event(
    data: str,
    seq: int = 0,
    node_id: Optional[str] = None,
    message_id: Optional[str] = None,
    source: str = "llm",
    attempt: int = 0,
    task_id: Optional[str] = None,
) -> CanonicalEvent:
    return CanonicalEvent(
        seq=seq,
        type=EVENT_TYPE_AI_CHUNK,
        source=source,
        attempt=attempt,
        payload={
            "data": data,
            "node_id": node_id or "",
            "message_id": message_id or "",
        },
        node_id=node_id,
        task_id=task_id,
    )


def create_mcp_event(
    data: str,
    seq: int = 0,
    node_id: Optional[str] = None,
    message_id: Optional[str] = None,
    source: str = "mcp",
    attempt: int = 0,
    task_id: Optional[str] = None,
) -> CanonicalEvent:
    return CanonicalEvent(
        seq=seq,
        type=EVENT_TYPE_MCP,
        source=source,
        attempt=attempt,
        payload={
            "data": data,
            "node_id": node_id or "",
            "message_id": message_id or "",
        },
        node_id=node_id,
        task_id=task_id,
    )
