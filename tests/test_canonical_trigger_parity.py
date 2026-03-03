from app.engine.canonical.execution_service import (
    TriggerSource,
    WorkflowExecutionService,
)
from app.engine.canonical.scheduled_adapter import ScheduledAdapter


def test_canonical_trigger_parity_across_sources():
    service = WorkflowExecutionService()
    payload = {
        "nodes": [{"id": "node_start", "type": "start", "data": {"name": "Start"}}],
        "edges": [],
        "global_variables": {},
        "start_node": "node_start",
    }

    api_env = service.execute(
        task_id="task-api",
        username="u",
        workflow_data=payload,
        source=TriggerSource.API,
    )
    queue_env = service.execute(
        task_id="task-queue",
        username="u",
        workflow_data=payload,
        source=TriggerSource.QUEUE,
    )
    cli_env = service.execute(
        task_id="task-cli",
        username="u",
        workflow_data=payload,
        source=TriggerSource.CLI,
    )
    scheduled_env = service.execute(
        task_id="task-scheduled",
        username="u",
        workflow_data=payload,
        source=TriggerSource.SCHEDULED,
        adapter=ScheduledAdapter(schedule_id="nightly", interval_seconds=3600),
    )

    assert api_env.execution_context["trigger"]["source"] == "api"
    assert queue_env.execution_context["trigger"]["source"] == "queue"
    assert cli_env.execution_context["trigger"]["source"] == "cli"
    assert scheduled_env.execution_context["trigger"]["source"] == "scheduled"

    for env in (api_env, queue_env, cli_env, scheduled_env):
        assert "execution_context" in env.workflow_data
        assert "trigger" in env.workflow_data["execution_context"]
