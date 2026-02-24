#!/usr/bin/env python3
"""
Minimal headless workflow runner without Docker.

This runner executes a workflow JSON using HostCodeSandbox (local execution)
and in-memory event handling. It requires:
- Redis for state (can be mocked for pure headless)
- CodeScanner (always runs)
- Graph validation

Usage:
    python run_workflow.py path/to/workflow.json [--validate-only]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

# Add backend to path
BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND_DIR))


class InMemoryEventSink:
    """Collects events in memory instead of Redis SSE."""

    def __init__(self):
        self.events: list[dict[str, Any]] = []
        self.node_results: dict[str, dict[str, Any]] = {}

    async def emit(self, event_type: str, data: dict[str, Any]) -> None:
        self.events.append({"type": event_type, "data": data})

    async def emit_node_start(self, node_id: str) -> None:
        await self.emit("node_start", {"node_id": node_id})

    async def emit_node_end(
        self, node_id: str, status: str, result: Any = None
    ) -> None:
        self.node_results[node_id] = {"status": status, "result": result}
        await self.emit(
            "node_end", {"node_id": node_id, "status": status, "result": result}
        )

    async def emit_workflow_start(self, task_id: str) -> None:
        await self.emit("workflow_start", {"task_id": task_id})

    async def emit_workflow_end(self, task_id: str, status: str) -> None:
        await self.emit("workflow_end", {"task_id": task_id, "status": status})


def load_workflow(path: str) -> dict[str, Any]:
    """Load workflow JSON from file."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Workflow not found: {path}")
    return json.loads(p.read_text("utf-8"))


def validate_workflow(workflow: dict[str, Any]) -> tuple[bool, str]:
    """Validate workflow structure without execution."""
    # Import here to avoid issues if deps missing
    try:
        from app.engine.graph import WorkflowGraph, TreeNode

        nodes = workflow.get("nodes", [])
        edges = workflow.get("edges", [])
        start_node = workflow.get("start_node", "n0")

        # Clear any previous TreeNode instances
        TreeNode._instances.clear()

        # Build and validate graph
        graph = WorkflowGraph(nodes=nodes, edges=edges, start_node=start_node)

        return True, "Graph valid"
    except Exception as e:
        return False, str(e)


async def run_workflow(
    workflow: dict[str, Any],
    event_sink: InMemoryEventSink | None = None,
) -> dict[str, Any]:
    """Execute workflow with in-memory execution."""
    import os
    import importlib

    # Force host sandbox (no Docker)
    os.environ["LAYRA_CODE_SANDBOX"] = "host"
    os.environ["ALLOW_HOST_SANDBOX"] = "1"

    # Import after env set
    from app.engine.graph import WorkflowGraph, TreeNode
    from app.engine.workflow_engine import WorkflowEngine

    nodes = workflow.get("nodes", [])
    edges = workflow.get("edges", [])
    global_variables = workflow.get("global_variables", {})
    start_node = workflow.get("start_node", "n0")

    task_id = str(uuid.uuid4())

    # Clear TreeNode instances
    TreeNode._instances.clear()

    # Create event sink
    if event_sink is None:
        event_sink = InMemoryEventSink()

    # Emit workflow start
    await event_sink.emit_workflow_start(task_id)

    try:
        # Execute with host sandbox
        async with WorkflowEngine(
            username="headless",
            nodes=nodes,
            edges=edges,
            global_variables=global_variables,
            start_node=start_node,
            task_id=task_id,
            breakpoints=[],
        ) as engine:
            # Override event emitter to use in-memory sink
            engine._send_node_event = event_sink.emit_node_start
            engine._send_workflow_event = event_sink.emit_workflow_start

            await engine.start(debug_resume=False, input_resume=False)

            await event_sink.emit_workflow_end(task_id, "completed")

            return {
                "task_id": task_id,
                "status": "completed",
                "global_variables": engine.global_variables,
                "node_results": event_sink.node_results,
                "events": event_sink.events,
            }
    except Exception as e:
        await event_sink.emit_workflow_end(task_id, f"failed: {str(e)}")
        return {
            "task_id": task_id,
            "status": "failed",
            "error": str(e),
            "events": event_sink.events,
        }


def print_results(result: dict[str, Any]) -> None:
    """Print execution results."""
    print(f"\n=== Workflow Result ===")
    print(f"Task ID: {result.get('task_id')}")
    print(f"Status: {result.get('status')}")

    if "error" in result:
        print(f"Error: {result['error']}")

    print(f"\n=== Global Variables ===")
    for key, value in result.get("global_variables", {}).items():
        print(f"  {key}: {value}")

    print(f"\n=== Node Results ===")
    for node_id, node_result in result.get("node_results", {}).items():
        status = node_result.get("status")
        print(f"  {node_id}: {status}")

    print(f"\n=== Events ({len(result.get('events', []))}) ===")
    for event in result.get("events", [])[:10]:  # Show first 10
        print(f"  {event['type']}: {event['data']}")
    if len(result.get("events", [])) > 10:
        print(f"  ... and {len(result['events']) - 10} more")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Headless workflow runner (no Docker)")
    parser.add_argument("workflow", help="Path to workflow JSON file")
    parser.add_argument("--validate-only", action="store_true", help="Validate only")
    parser.add_argument("--output", help="Output file for results (JSON)")

    args = parser.parse_args(argv)

    # Load workflow
    try:
        workflow = load_workflow(args.workflow)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    # Validate-only mode
    if args.validate_only:
        valid, message = validate_workflow(workflow)
        if valid:
            print(f"✓ {message}")
            return 0
        else:
            print(f"✗ Validation failed: {message}", file=sys.stderr)
            return 2

    # Run workflow
    print(f"Running workflow: {args.workflow}")
    result = asyncio.run(run_workflow(workflow))

    # Print results
    print_results(result)

    # Save output if requested
    if args.output:
        output_path = Path(args.output)
        output_path.write_text(json.dumps(result, indent=2, ensure_ascii=False))
        print(f"\nResults saved to: {output_path}")

    return 0 if result.get("status") == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
