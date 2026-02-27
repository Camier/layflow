"""Headless workflow runner (local workspace).

This script is intentionally minimal and is primarily used by:
- `scripts/headless.sh`
- `scripts/smoke_headless_pause_v5.sh`

It supports two modes:
- validate-only: load JSON, build WorkflowEngine graph, exit without execution
- run: execute until completion or pause (breakpoints / input nodes)

Notes:
- Execution requires Redis, and may require Milvus/model server depending on nodes.
- Imports are wired by adding the local `backend/` directory to sys.path.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _parse_kv(value: str) -> tuple[str, Any]:
    if "=" not in value:
        raise ValueError("Expected KEY=VALUE")
    k, v = value.split("=", 1)
    k = k.strip()
    if not k:
        raise ValueError("Empty key")

    v = v.strip()
    if not v:
        return k, ""

    # Best-effort JSON decode so callers can pass numbers/bools/objects.
    try:
        return k, json.loads(v)
    except Exception:
        return k, v


def _load_workflow_json(path: str) -> dict[str, Any]:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"workflow json not found: {path}")
    return json.loads(p.read_text("utf-8"))


def _as_bool(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _wire_litellm(workflow: dict[str, Any]) -> None:
    """Optionally rewrite VLM node modelConfig to an existing LiteLLM proxy.

    CANONICAL LiteLLM INSTANCE:
    - Docker container `litellm` at http://127.0.0.1:4000
    - Do NOT start a local LiteLLM proxy - use the Docker instance only
    - Configured with cogito and other models

    Enabled by env:
    - `LAYFLOW_WIRE_LITELLM=1`

    Optional envs:
    - `LITELLM_PROXY_URL` (preferred)
    - `OPENAI_API_BASE` (fallback proxy URL)
    - `LITELLM_API_KEY` (fallback: LITELLM_MASTER_KEY, then OPENAI_API_KEY)
    - `LITELLM_MODEL_MAP_JSON` (JSON object: old_model_name -> new_model_name)
    - `LAYFLOW_FORCE_NON_STREAM=1` (force non-stream completion mode for VLM nodes)
    """

    # Try to import settings for fallback values
    try:
        from app.core.config import settings

        has_settings = True
    except ImportError:
        has_settings = False

    # Determine if wiring is enabled via env var or settings
    wire_enabled = _as_bool(os.getenv("LAYFLOW_WIRE_LITELLM"))
    if not wire_enabled and has_settings and settings.litellm_proxy_url:
        wire_enabled = True

    if not wire_enabled:
        import sys

        print(f"[layflow] LAYFLOW_WIRE_LITELLM not enabled", file=sys.stderr)
        return

    # Get proxy URL from env or settings
    litellm_url = (
        os.getenv("LITELLM_PROXY_URL") or os.getenv("OPENAI_API_BASE") or ""
    ).strip()
    if not litellm_url and has_settings and settings.litellm_proxy_url:
        litellm_url = settings.litellm_proxy_url.strip()

    # Ensure the proxy URL ends with /v1 if not already present
    if litellm_url and not litellm_url.endswith("/v1"):
        litellm_url = litellm_url.rstrip("/") + "/v1"

    if not litellm_url:
        raise RuntimeError(
            "LAYFLOW_WIRE_LITELLM=1 but no proxy URL found. "
            "Set LITELLM_PROXY_URL (preferred) or OPENAI_API_BASE."
        )

    # Get API key from env or settings
    litellm_api_key = (
        os.getenv("LITELLM_API_KEY")
        or os.getenv("LITELLM_MASTER_KEY")
        or os.getenv("OPENAI_API_KEY")
        or ""
    ).strip()
    if not litellm_api_key and has_settings and settings.litellm_master_key:
        litellm_api_key = settings.litellm_master_key.strip()

    force_non_stream = _as_bool(os.getenv("LAYFLOW_FORCE_NON_STREAM"))

    model_map: dict[str, str] = {
        "deepseek-chat": "minimax/minimax-m2.5",
        "deepseek-reasoner": "minimax/minimax-m2.5",
        "kimi-coding": "minimax/minimax-m2.5",
        "cliproxy/kimi-coding": "minimax/minimax-m2.5",
        "zai-glm-5-coding": "minimax/minimax-m2.5",
        "minimax/chat-elite": "minimax/minimax-m2.5",
    }
    raw_map = (os.getenv("LITELLM_MODEL_MAP_JSON") or "").strip()
    if raw_map:
        try:
            decoded = json.loads(raw_map)
            if isinstance(decoded, dict):
                model_map.update(
                    {
                        str(k): str(v)
                        for k, v in decoded.items()
                        if str(k).strip() and str(v).strip()
                    }
                )
        except Exception:
            pass

    nodes = workflow.get("nodes")
    if not isinstance(nodes, list):
        return

    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_type = node.get("node_type") or node.get("type")
        if node_type != "vlm":
            continue

        data = node.get("data")
        if not isinstance(data, dict):
            continue
        model_cfg = data.get("modelConfig")
        if not isinstance(model_cfg, dict):
            continue

        model_cfg["model_url"] = litellm_url
        if litellm_api_key:
            model_cfg["api_key"] = litellm_api_key
        if force_non_stream:
            model_cfg["force_non_stream"] = True

        current_model = model_cfg.get("model_name")
        if isinstance(current_model, str) and current_model in model_map:
            model_cfg["model_name"] = model_map[current_model]


async def _validate_only(
    *, username: str, workflow: dict[str, Any], breakpoints: list[str]
) -> dict[str, Any]:
    nodes = workflow.get("nodes") or []
    edges = workflow.get("edges") or []
    global_variables = workflow.get("global_variables") or {}
    start_node = workflow.get("start_node") or "node_start"

    # Validate without importing the full engine (keeps validate-only light and
    # avoids optional deps like docker).
    import importlib

    WorkflowGraph = importlib.import_module("app.engine.graph").WorkflowGraph

    try:
        WorkflowGraph(nodes=nodes, edges=edges, start_node=start_node)
    except Exception as e:
        return {"ok": False, "error": str(e)}

    if not isinstance(global_variables, dict):
        return {"ok": False, "error": "global_variables must be a JSON object"}

    # breakpoints are accepted but not validated here.
    _ = (username, breakpoints)
    return {"ok": True}


async def _run(
    *,
    username: str,
    task_id: str,
    workflow: dict[str, Any],
    breakpoints: list[str],
    output_dir: str | None = None,
) -> dict[str, Any]:
    import importlib

    WorkflowEngine = importlib.import_module(
        "app.engine.workflow_engine"
    ).WorkflowEngine

    nodes = workflow.get("nodes") or []
    edges = workflow.get("edges") or []
    global_variables = workflow.get("global_variables") or {}
    start_node = workflow.get("start_node") or "node_start"

    async with WorkflowEngine(
        username=username,
        nodes=nodes,
        edges=edges,
        global_variables=global_variables,
        start_node=start_node,
        task_id=task_id,
        breakpoints=breakpoints,
    ) as engine:
        # Resume modes mimic the API/queue behavior:
        # - load_state() restores execution_stack + globals from Redis
        # - start(debug_resume/input_resume) controls skip flags
        resume_debug = bool(workflow.get("__resume_debug"))
        resume_input = bool(workflow.get("__resume_input"))
        if resume_debug or resume_input:
            if await engine.load_state():
                pass
            else:
                return {
                    "task_id": task_id,
                    "ok": False,
                    "error": "Workflow expired (no saved state in Redis)",
                }

        if not engine.execution_stack:
            return {"task_id": task_id, "ok": False, "error": "invalid_graph"}

        await engine.start(resume_debug, resume_input)

        # If paused, persist state for later resume.
        if engine.break_workflow:
            await engine.save_state()
            status = "pause"
        elif engine.break_workflow_get_input:
            await engine.save_state()
            status = "vlm_input"
        else:
            status = "completed"

        result = {"task_id": task_id, "ok": True, "status": status}

        # Write output to disk if requested and workflow completed successfully
        if output_dir and status == "completed":
            try:
                out_path = Path(output_dir) / task_id
                out_path.mkdir(parents=True, exist_ok=True)

                # Serialize global_variables, skipping unserializable values
                serializable_vars: dict[str, Any] = {}
                for k, v in engine.global_variables.items():
                    try:
                        json.dumps({k: v})  # Test serializability
                        serializable_vars[k] = v
                    except (TypeError, ValueError):
                        # Skip unserializable values (e.g., complex objects)
                        pass

                gv_path = out_path / "global_variables.json"
                gv_path.write_text(
                    json.dumps(serializable_vars, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                # Never fail the workflow result due to output writing issues
                pass

        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workflow", required=True, help="Path to workflow JSON file")
    parser.add_argument(
        "--username",
        default="",
        help="Username to use (default: settings.default_username)",
    )
    parser.add_argument(
        "--task-id", default="", help="Optional task id (default: random UUID)"
    )
    parser.add_argument(
        "--validate-only", action="store_true", help="Validate only; do not execute"
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        help="Set global variable KEY=VALUE (VALUE parsed as JSON if possible)",
    )
    parser.add_argument(
        "--breakpoints",
        default="",
        help="Comma-separated node ids that should pause execution when reached",
    )
    parser.add_argument(
        "--resume-debug",
        action="store_true",
        help="Resume an existing paused task_id (debug resume; skips debug breakpoints)",
    )
    parser.add_argument(
        "--resume-input",
        action="store_true",
        help="Resume an existing paused task_id (input resume; skips VLM chatflow input pause)",
    )
    parser.add_argument(
        "--output-dir",
        default="",
        help="Directory to write output files (global_variables.json) after successful completion",
    )
    args = parser.parse_args(argv)

    username = (args.username or "").strip() or "miko"
    if args.resume_debug and args.resume_input:
        raise SystemExit(
            "ERROR: --resume-debug and --resume-input are mutually exclusive"
        )

    if args.resume_debug or args.resume_input:
        task_id = (args.task_id or "").strip()
        if not task_id:
            raise SystemExit("ERROR: --task-id is required when resuming")
    else:
        task_id = (args.task_id or "").strip() or str(uuid.uuid4())
    breakpoints = [x.strip() for x in (args.breakpoints or "").split(",") if x.strip()]

    workflow = _load_workflow_json(args.workflow)
    _wire_litellm(workflow)
    workflow.setdefault("global_variables", {})
    for raw in args.set or []:
        k, v = _parse_kv(raw)
        workflow["global_variables"][k] = v

    # Internal flags passed down to _run (kept out of global_variables).
    if args.resume_debug:
        workflow["__resume_debug"] = True
    if args.resume_input:
        workflow["__resume_input"] = True

    if args.validate_only:
        result = asyncio.run(
            _validate_only(
                username=username, workflow=workflow, breakpoints=breakpoints
            )
        )
        result["task_id"] = task_id
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 2

    result = asyncio.run(
        _run(
            username=username,
            task_id=task_id,
            workflow=workflow,
            breakpoints=breakpoints,
            output_dir=(args.output_dir or "").strip() or None,
        )
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
