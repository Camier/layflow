from __future__ import annotations

import pytest

from app.engine.canonical.execution_service import (
    TriggerSource,
    WorkflowExecutionService,
)


def test_trigger_source_from_value_accepts_all_supported_sources() -> None:
    assert TriggerSource.from_value("api") == TriggerSource.API
    assert TriggerSource.from_value("QUEUE") == TriggerSource.QUEUE
    assert TriggerSource.from_value("Cli") == TriggerSource.CLI
    assert TriggerSource.from_value("scheduled") == TriggerSource.SCHEDULED


def test_trigger_source_from_value_rejects_unsupported_source() -> None:
    with pytest.raises(ValueError, match="Invalid trigger source"):
        TriggerSource.from_value("webhook")


def test_execute_injects_trigger_metadata_into_execution_context() -> None:
    service = WorkflowExecutionService()
    workflow_data = {"nodes": [], "edges": [], "execution_context": {"seed": "ok"}}

    envelope = service.execute(
        task_id="task-123",
        username="tester",
        workflow_data=workflow_data,
        source="api",
        metadata={"request_id": "req-42"},
    )

    assert envelope.execution_context["seed"] == "ok"
    assert envelope.execution_context["trigger"]["source"] == "api"
    assert envelope.execution_context["trigger"]["request_id"] == "req-42"


def test_resume_tags_resume_mode_in_trigger_metadata() -> None:
    service = WorkflowExecutionService()
    workflow_data = {"nodes": [], "edges": []}

    envelope = service.resume(
        task_id="task-456",
        username="tester",
        workflow_data=workflow_data,
        source=TriggerSource.QUEUE,
        mode="debug_resume",
    )

    assert envelope.execution_context["trigger"]["source"] == "queue"
    assert envelope.execution_context["trigger"]["resume_mode"] == "debug_resume"
