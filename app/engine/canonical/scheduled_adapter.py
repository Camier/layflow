from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.engine.canonical.execution_service import TriggerAdapter, TriggerSource


@dataclass(frozen=True)
class ScheduledAdapter(TriggerAdapter):
    source: TriggerSource = TriggerSource.SCHEDULED
    schedule_id: str | None = None
    cron_expression: str | None = None
    interval_seconds: int | None = None
    scheduled_time: datetime | None = None
    timezone_name: str | None = None

    def build_metadata(self, *, task_id: str, username: str) -> dict[str, Any]:
        triggered_at = self.scheduled_time or datetime.now(timezone.utc)
        metadata: dict[str, Any] = {
            "task_id": task_id,
            "username": username,
            "triggered_at": triggered_at.isoformat(),
        }
        if self.schedule_id:
            metadata["schedule_id"] = self.schedule_id
        if self.cron_expression:
            metadata["cron_expression"] = self.cron_expression
        if self.interval_seconds is not None:
            metadata["interval_seconds"] = self.interval_seconds
        if self.timezone_name:
            metadata["timezone"] = self.timezone_name
        return metadata


__all__ = ["ScheduledAdapter"]
