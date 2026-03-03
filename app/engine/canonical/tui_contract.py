"""TUI data contract for workflow snapshot hydration."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


class NodeType(str, Enum):
    START = "start"
    VLM = "vlm"
    CODE = "code"
    LOOP = "loop"
    CONDITION = "condition"
    INPUT = "input"
    LLM = "llm"


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class NodeSnapshot:
    node_id: str
    type: NodeType
    name: str
    status: NodeStatus
    attempt: int = 1
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    duration: Optional[float] = None
    error: Optional[str] = None
    result_excerpt: Optional[str] = None
    seq_context: Optional[int] = None


@dataclass(frozen=True)
class WorkflowSnapshot:
    run_id: str
    status: NodeStatus
    nodes: dict[str, NodeSnapshot] = field(default_factory=dict)
    latest_seq: int = 0
    created_at: Optional[str] = None


DEFAULT_TRUNCATION_LIMIT = 120

SENSITIVE_KEY_PATTERNS = re.compile(
    r"(?i)(api[_-]?key|password|secret|token|credential|auth)",
    re.IGNORECASE,
)


def truncate_result(
    result: Any,
    limit: int = DEFAULT_TRUNCATION_LIMIT,
    suffix: str = "...",
) -> Optional[str]:
    if result is None:
        return None

    if isinstance(result, str):
        text = result
    elif isinstance(result, (dict, list)):
        import json

        text = json.dumps(result)
    else:
        text = str(result)

    if not text:
        return None

    if len(text) <= limit:
        return text

    return text[: limit - len(suffix)] + suffix


def sanitize_value(value: Any) -> Any:
    if value is None:
        return None

    if isinstance(value, dict):
        return {k: sanitize_value(v) for k, v in value.items()}

    if isinstance(value, list):
        return [sanitize_value(item) for item in value]

    if isinstance(value, str):
        lower_val = value.lower().strip()

        credential_prefixes = (
            "bearer ",
            "token ",
            "api_key=",
            "apikey=",
            "password=",
            "secret=",
            "sk-",
        )

        if lower_val.startswith(credential_prefixes):
            return "[REDACTED]"

        if 1 <= len(value) <= 30:
            if SENSITIVE_KEY_PATTERNS.search(value):
                return "[REDACTED]"

        return value

    return value


def sanitize_dict(data: dict[str, Any]) -> dict[str, Any]:
    redact_keys = {
        "api_key",
        "apiKey",
        "api-key",
        "password",
        "passwd",
        "secret",
        "secret_key",
        "secretKey",
        "token",
        "auth_token",
        "authToken",
        "credential",
        "credentials",
    }

    sanitized: dict[str, Any] = {}

    for key, value in data.items():
        if key.lower() in {k.lower() for k in redact_keys}:
            sanitized[key] = "[REDACTED]"
        else:
            sanitized[key] = sanitize_value(value)

    return sanitized


def create_node_snapshot(
    node_id: str,
    node_type: str,
    name: str,
    status: str | NodeStatus,
    attempt: int = 1,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    error: Optional[str] = None,
    result: Any = None,
    seq_context: Optional[int] = None,
    truncate_limit: int = DEFAULT_TRUNCATION_LIMIT,
) -> NodeSnapshot:
    normalized_type = NodeType(node_type.lower())

    normalized_status = (
        NodeStatus(status.lower()) if isinstance(status, str) else status
    )

    duration: Optional[float] = None
    if start_time and end_time:
        try:
            start_dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
            end_dt = datetime.fromisoformat(end_time.replace("Z", "+00:00"))
            duration = (end_dt - start_dt).total_seconds()
        except (ValueError, AttributeError):
            pass

    sanitized_result = sanitize_value(result)
    result_excerpt = truncate_result(sanitized_result, limit=truncate_limit)

    if error:
        if isinstance(error, dict):
            sanitized_error = str(sanitize_dict(error))
        else:
            sanitized_error = str(sanitize_value(error))
    else:
        sanitized_error = None

    return NodeSnapshot(
        node_id=node_id,
        type=normalized_type,
        name=name,
        status=normalized_status,
        attempt=attempt,
        start_time=start_time,
        end_time=end_time,
        duration=duration,
        error=sanitized_error,
        result_excerpt=result_excerpt,
        seq_context=seq_context,
    )


def create_workflow_snapshot(
    run_id: str,
    status: str | NodeStatus,
    nodes: Optional[dict[str, NodeSnapshot]] = None,
    latest_seq: int = 0,
    created_at: Optional[str] = None,
) -> WorkflowSnapshot:
    normalized_status = (
        NodeStatus(status.lower()) if isinstance(status, str) else status
    )

    if created_at is None:
        created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    return WorkflowSnapshot(
        run_id=run_id,
        status=normalized_status,
        nodes=nodes or {},
        latest_seq=latest_seq,
        created_at=created_at,
    )
