import json
import uuid
from collections.abc import Awaitable
from typing import TypeVar, cast
from fastapi import APIRouter, Depends, HTTPException
from app.db.redis import redis
from app.models.workflow import (
    GetTools,
    NodesInput,
    TestConditionNode,
    TestFunctionCode,
    Workflow,
    WorkflowCreate,
    WorkflowRenameInput,
)
from app.common.timezone import beijing_time_now
from app.engine.mcp_tools import mcp_list_tools
from app.engine.sandbox import CodeSandbox
from app.engine.workflow_engine import WorkflowEngine
from app.core.config import settings
from app.db.repositories.repository_manager import (
    RepositoryManager,
    get_repository_manager,
)
from app.common.task_queue import task_queue_manager
from app.core.logging import logger

router = APIRouter()

# Use settings.default_username instead of hardcoded string
USERNAME = settings.default_username

_TValue = TypeVar("_TValue")


async def _await_if_needed(result: _TValue | Awaitable[_TValue]) -> _TValue:
    if isinstance(result, Awaitable):
        return await cast(Awaitable[_TValue], result)
    return result


@router.post(
    "/execute",
    summary="Execute a workflow",
    description="Execute a DAG-based workflow with code nodes, LLM nodes, and control flow. Supports debugging with breakpoints and resume functionality.",
)
async def execute_workflow(
    workflow: Workflow,
):
    try:
        # 使用异步上下文管理器
        async with WorkflowEngine(
            username=USERNAME,
            nodes=workflow.nodes,
            edges=workflow.edges,
            global_variables=workflow.global_variables,
            start_node=workflow.start_node,
        ) as engine:
            # 验证工作流结构
            # 验证工作流结构
            graph_result = engine.get_graph()
            if not graph_result[0]:
                return {"code": -1, "msg": graph_result[-1]}
    except ValueError as e:
        return {"code": -2, "msg": str(e)}
    except Exception as e:
        return {"code": -3, "msg": f"System Error: {str(e)}"}

    # 初始化Redis状态
    redis_conn = await redis.get_task_connection()

    if workflow.debug_resume_task_id or workflow.input_resume_task_id:
        task_id = (
            workflow.debug_resume_task_id
            if workflow.debug_resume_task_id
            else workflow.input_resume_task_id
        )

        state_key = f"workflow:{task_id}:state"
        state = await redis_conn.get(state_key)
        if not state:
            raise HTTPException(status_code=408, detail="任务过期，请重新执行！")

        # 调试阶段合并更新全局变量
        if workflow.debug_resume_task_id:
            state_data = json.loads(state)

            # 更新全局变量（深合并）
            def deep_update(target, source):
                for k, v in source.items():
                    if isinstance(v, dict) and k in target:
                        deep_update(target[k], v)
                    else:
                        target[k] = v

            deep_update(state_data["global_variables"], workflow.global_variables)

            # 保存更新后的状态
            await redis_conn.setex(state_key, 3600, json.dumps(state_data))
    else:
        task_id = str(uuid.uuid4())

    # 存储任务元数据
    await _await_if_needed(
        redis_conn.hset(
            name=f"workflow:{task_id}",
            mapping={
                "status": "pending",
                "username": USERNAME,
                "start_time": str(beijing_time_now()),
                "result": "",
                "error": "",
            },
        )
    )

    # 存储节点状态
    node_mapping = {node["id"]: "0" for node in workflow.nodes}
    await _await_if_needed(
        redis_conn.hset(name=f"workflow:{task_id}:nodes", mapping=node_mapping)
    )

    # 创建独立的事件流（Stream类型）
    await _await_if_needed(
        redis_conn.xadd(
            f"workflow:events:{task_id}",  # 使用新的事件流键
            {
                "type": "workflow",
                "status": "initializing",
                "result": "",
                "error": "",
                "create_time": str(beijing_time_now()),
            },
        )
    )

    pipeline = redis_conn.pipeline()
    pipeline.expire(f"workflow:{task_id}", 3600)
    pipeline.expire(f"workflow:{task_id}:nodes", 3600)
    pipeline.expire(f"workflow:events:{task_id}", 3600)  # 新增事件流过期设置
    await _await_if_needed(pipeline.execute())

    # 发送到任务队列
    await task_queue_manager.send_workflow_task(
        task_id=task_id,
        workflow_data=workflow.model_dump(),
        username=USERNAME,
        debug_resume=True if workflow.debug_resume_task_id else False,
        input_resume=True if workflow.input_resume_task_id else False,
    )

    logger.info(f"queued workflow:{task_id}")

    return {"code": 0, "task_id": task_id, "msg": "Task queued"}


# 测试python代码
@router.post("/test_code", response_model=dict)
async def execute_test_code(
    function_node: TestFunctionCode,
):
    test_workflow = {
        "global_variables": function_node.global_variables,
        "nodes": [
            {
                "id": "node_start",
                "type": "start",
                "data": {"name": "Start"},
            },
            {
                "id": function_node.node_id,
                "type": "code",
                "data": {
                    "name": function_node.name,
                    "code": function_node.code,
                    "pip": function_node.pip,
                    "imageUrl": function_node.image_url,
                },
            },
        ],
        "edges": [
            {"source": "node_start", "target": function_node.node_id},
        ],
    }

    try:
        # 使用异步上下文管理器
        async with WorkflowEngine(
            username=USERNAME,
            nodes=test_workflow["nodes"],
            edges=test_workflow["edges"],
            global_variables=test_workflow["global_variables"],
            docker_image_use=function_node.docker_image_use,
            need_save_image=function_node.send_save_image,
        ) as engine:
            # 验证工作流结构
            graph_result = engine.get_graph()
            if not graph_result[0]:
                return {"code": -1, "result": "", "msg": graph_result[-1]}

            # 执行工作流
            await engine.start()
            return {"code": 0, "result": engine.context, "msg": ""}

    except ValueError as e:
        return {"code": -2, "result": "", "msg": str(e)}
    except Exception as e:
        return {"code": -3, "result": "", "msg": f"System Error: {str(e)}"}


# 测试条件节点
@router.post("/test_condition", response_model=dict)
async def execute_test_condition(
    condition_node: TestConditionNode,
):
    test_workflow = {
        "global_variables": condition_node.global_variables,
        "nodes": [
            {
                "id": "node_start",
                "type": "start",
                "data": {"name": "start"},
            },
            {
                "id": condition_node.node_id,
                "type": "condition",
                "data": {
                    "name": condition_node.name,
                    "conditions": condition_node.conditions,
                },
            },
        ],
        "edges": [
            {"source": "node_start", "target": condition_node.node_id},
        ],
    }

    try:
        # 使用异步上下文管理器
        async with WorkflowEngine(
            username=USERNAME,
            nodes=test_workflow["nodes"],
            edges=test_workflow["edges"],
            global_variables=test_workflow["global_variables"],
        ) as engine:
            # 验证工作流结构
            graph_result = engine.get_graph()
            if not graph_result[0]:
                return {"code": -1, "result": "", "msg": graph_result[-1]}

            # 执行工作流
            await engine.start()
            return {"code": 0, "result": engine.context, "msg": ""}

    except ValueError as e:
        return {"code": -2, "result": "", "msg": str(e)}
    except Exception as e:
        return {"code": -3, "result": "", "msg": f"System Error: {str(e)}"}


# 创建或修改workflow
@router.post("/workflows", response_model=dict)
async def create_workflow(
    workflow: WorkflowCreate,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    if workflow.workflow_id == "":
        workflow_id = USERNAME + "_" + str(uuid.uuid4())  # 生成 UUIDv4,
    else:
        workflow_id = workflow.workflow_id
    await repo_manager.workflow.update_workflow(
        workflow_id=workflow_id,
        username=USERNAME,
        workflow_name=workflow.workflow_name,
        workflow_config=workflow.workflow_config,
        start_node=workflow.start_node,
        global_variables=workflow.global_variables,
        nodes=workflow.nodes,
        edges=workflow.edges,
    )
    return {"status": "success"}


# 修改会话名称
@router.post("/workflows/rename", response_model=dict)
async def re_name(
    renameInput: WorkflowRenameInput,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.workflow.update_workflow_name(
        renameInput.workflow_id, renameInput.workflow_new_name
    )
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail="Workflow not found")
    return result


# 获取指定 workflow_id 的完整会话记录
@router.get("/workflows/{workflow_id}", response_model=dict)
async def get_workflow(
    workflow_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    workflow = await repo_manager.workflow.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")

    return {
        "workflow_id": workflow["workflow_id"],
        "workflow_name": workflow["workflow_name"],
        "workflow_config": workflow["workflow_config"],
        "username": workflow["username"],
        "nodes": workflow["nodes"],
        "edges": workflow["edges"],
        "start_node": workflow["start_node"],
        "global_variables": workflow["global_variables"],
        "created_at": workflow["created_at"].isoformat(),
        "last_modify_at": workflow["last_modify_at"].isoformat(),
    }


# 查询所有会话
@router.get("/workflows", response_model=list)
async def get_workflows_by_user(
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    workflows = await repo_manager.workflow.get_workflows_by_user(USERNAME)
    if not workflows:
        return []
    return [
        {
            "workflow_id": workflow["workflow_id"],
            "workflow_name": workflow["workflow_name"],
            "workflow_config": workflow["workflow_config"],
            "created_at": workflow["created_at"].isoformat(),
            "last_modify_at": workflow["last_modify_at"].isoformat(),
        }
        for workflow in workflows
    ]


# 删除指定会话
@router.delete("/workflows/{workflow_id}", response_model=dict)
async def delete_workflow(
    workflow_id: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.workflow.delete_workflow(workflow_id)
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


# 保存自定义节点
@router.post("/nodes", response_model=dict)
async def save_custom_nodes(
    custom_node: NodesInput,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.node.update_custom_nodes(
        USERNAME, custom_node.custom_node_name, custom_node.custom_node
    )
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/nodes", response_model=dict)
async def get_custom_nodes(
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.node.get_custom_nodes(USERNAME)
    return result


# 删除自定义节点
@router.delete("/nodes/{custom_node_name}", response_model=dict)
async def delete_nodes(
    custom_node_name: str,
    repo_manager: RepositoryManager = Depends(get_repository_manager),
):
    result = await repo_manager.node.delete_custom_nodes(USERNAME, custom_node_name)
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/{task_id}/cancel")
async def cancel_workflow(
    task_id: str,
):
    redis_conn = await redis.get_task_connection()

    # 检查任务是否存在
    exists = await redis_conn.exists(f"workflow:{task_id}")
    if not exists:
        return {"status": "error", "message": "Task not found"}

    # 更新状态为取消中
    await _await_if_needed(
        redis_conn.hset(
            f"workflow:{task_id}:operator",
            mapping={"status": "canceling", "end_time": str(beijing_time_now())},
        )
    )

    return {"status": "success", "message": "Cancellation requested"}


@router.post("/mcp_tool_list")
async def mcp_tool_list(
    get_tools: GetTools,
):
    result = await mcp_list_tools(
        get_tools.mcp_url,
        get_tools.mcp_headers,
        get_tools.mcp_timeout,
        get_tools.mcp_sse_read_timeout,
    )

    return {"status": "success", "tools": result}


@router.get("/docker_image_list")
async def docker_image_list():
    images = await CodeSandbox.get_all_images()
    sandbox_images = ["python-sandbox:latest"]
    for image in images:
        if image.startswith("sandbox-" + USERNAME + "-"):
            sandbox_images.append("-".join(image.split("-")[2:]))
    return {"status": "success", "images": sandbox_images}


@router.delete("/{image_name}/docker_image/")
async def delete_docker_image(
    image_name: str,
):
    processed_image_name = "sandbox-" + USERNAME + "-" + image_name
    result = await CodeSandbox.delete_image(processed_image_name, True)
    return result
