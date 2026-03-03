from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol


class TriggerSource(str, Enum):
    API = "api"
    QUEUE = "queue"
    CLI = "cli"
    SCHEDULED = "scheduled"

    @classmethod
    def from_value(cls, value: TriggerSource | str) -> TriggerSource:
        if isinstance(value, cls):
            return value

        normalized = value.strip().lower()
        for source in cls:
            if source.value == normalized:
                return source

        valid_sources = ", ".join(source.value for source in cls)
        raise ValueError(
            f"Invalid trigger source '{value}'. Expected one of: {valid_sources}"
        )


@dataclass(frozen=True)
class TriggerMetadata:
    source: TriggerSource
    details: dict[str, Any]

    def to_context(self) -> dict[str, Any]:
        return {"source": self.source.value, **self.details}


class TriggerAdapter(Protocol):
    source: TriggerSource

    def build_metadata(self, *, task_id: str, username: str) -> dict[str, Any]: ...


@dataclass(frozen=True)
class WorkflowExecutionEnvelope:
    task_id: str
    username: str
    workflow_data: dict[str, Any]
    trigger_metadata: TriggerMetadata
    execution_context: dict[str, Any]


class WorkflowExecutionService:
    def _resolve_metadata(
        self,
        *,
        source: TriggerSource | str,
        task_id: str,
        username: str,
        adapter: TriggerAdapter | None,
        metadata: dict[str, Any] | None,
    ) -> TriggerMetadata:
        trigger_source = TriggerSource.from_value(source)

        details: dict[str, Any] = {}
        if adapter is not None:
            adapter_source = TriggerSource.from_value(adapter.source)
            if adapter_source != trigger_source:
                raise ValueError(
                    "Trigger adapter source mismatch: "
                    f"adapter={adapter_source.value}, source={trigger_source.value}"
                )
            details.update(adapter.build_metadata(task_id=task_id, username=username))

        if metadata:
            details.update(metadata)

        return TriggerMetadata(source=trigger_source, details=details)

    def execute(
        self,
        *,
        task_id: str,
        username: str,
        workflow_data: dict[str, Any],
        source: TriggerSource | str,
        adapter: TriggerAdapter | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> WorkflowExecutionEnvelope:
        trigger_metadata = self._resolve_metadata(
            source=source,
            task_id=task_id,
            username=username,
            adapter=adapter,
            metadata=metadata,
        )
        workflow_payload = dict(workflow_data)
        execution_context = dict(workflow_payload.get("execution_context") or {})
        execution_context["trigger"] = trigger_metadata.to_context()
        workflow_payload["execution_context"] = execution_context

        return WorkflowExecutionEnvelope(
            task_id=task_id,
            username=username,
            workflow_data=workflow_payload,
            trigger_metadata=trigger_metadata,
            execution_context=execution_context,
        )

    def resume(
        self,
        *,
        task_id: str,
        username: str,
        workflow_data: dict[str, Any],
        source: TriggerSource | str,
        adapter: TriggerAdapter | None = None,
        metadata: dict[str, Any] | None = None,
        mode: str,
    ) -> WorkflowExecutionEnvelope:
        return self.execute(
            task_id=task_id,
            username=username,
            workflow_data=workflow_data,
            source=source,
            adapter=adapter,
            metadata={"resume_mode": mode, **(metadata or {})},
        )

    def cancel(
        self,
        *,
        task_id: str,
        source: TriggerSource | str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        trigger_source = TriggerSource.from_value(source)
        context = {"task_id": task_id, "source": trigger_source.value}
        if metadata:
            context.update(metadata)
        return context
