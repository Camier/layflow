from fastapi import FastAPI, APIRouter, HTTPException, Request
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Any, List, Type, Optional
from pydantic import BaseModel
from app.common.validation import validate_json
from app.core.logging import logger
from app.common.error_handlers import (
    http_exception_handler,
    general_exception_handler,
)
from app.core.config import settings


class FastAPIFramework:
    def __init__(self, debug_mode: bool):
        self.app = FastAPI(
            debug=debug_mode,
            title="Layflow API",
            description="""
## Layflow Thesis Workspace

A Python FastAPI backend with workflow engine, RAG tooling, and knowledge base management.

### Features
- **Chat & Conversations**: RAG-powered chat with streaming responses
- **Workflows**: DAG-based workflow orchestration with Docker sandbox
- **Knowledge Bases**: Document indexing and retrieval with Milvus
- **RAG Pipeline**: Dense/sparse retrieval with evidence blocks

### Architecture
- FastAPI with async support
- MongoDB for persistence
- Redis for caching and task queues
- Milvus for vector search
- Docker for code sandboxing
""",
            version="2.0.0",
            docs_url="/api/docs",
            redoc_url="/api/redoc",
            openapi_tags=[
                {
                    "name": "chat",
                    "description": "Chat and conversation endpoints with RAG support",
                },
                {
                    "name": "workflow",
                    "description": "Workflow execution and management",
                },
                {
                    "name": "knowledge-base",
                    "description": "Knowledge base CRUD and search",
                },
                {"name": "config", "description": "Configuration and settings"},
                {"name": "health", "description": "Health check endpoints"},
                {"name": "eval", "description": "Evaluation and metrics endpoints"},
                {"name": "thesis", "description": "Thesis-specific operations"},
            ],
            contact={
                "name": "Layflow Team",
            },
            license_info={
                "name": "MIT",
            },
        )
        # self.app.add_middleware(LoggingMiddleware)
        self.executor = ThreadPoolExecutor(max_workers=settings.max_workers)
        self.app.add_exception_handler(HTTPException, http_exception_handler)  # type: ignore[arg-type]
        self.app.add_exception_handler(Exception, general_exception_handler)  # type: ignore[arg-type]
        logger.info("FastAPI Framework initialized")

    def create_router(self, prefix: str) -> APIRouter:
        return APIRouter(prefix=prefix)

    def register_task(
        self,
        router: APIRouter,
        path: str,
        task_function: Callable[..., Any],
        request_model: Optional[Type[BaseModel]] = None,
        methods: List[str] = ["GET"],
        is_async: bool = False,
    ):
        if is_async:

            async def async_wrapper(request: Request):
                try:
                    if request_model:
                        body = await request.json()
                        validated_data = validate_json(request_model, body)
                        result = await task_function(**validated_data.model_dump())
                    else:
                        result = await task_function()
                    return {"result": result}
                except HTTPException as e:
                    raise e
                except Exception as e:
                    logger.error(
                        f"Error executing async task {task_function.__name__}: {e}"
                    )
                    raise HTTPException(status_code=500, detail="Task execution failed")

            router.add_api_route(path, async_wrapper, methods=methods)
        else:

            async def sync_wrapper(request: Request):
                loop = asyncio.get_running_loop()
                try:
                    if request_model:
                        body = await request.json()
                        validated_data = validate_json(request_model, body)
                        func_args = validated_data.model_dump()
                        result = await loop.run_in_executor(
                            self.executor, lambda: task_function(**func_args)
                        )
                    else:
                        result = await loop.run_in_executor(
                            self.executor, task_function
                        )
                    return {"result": result}
                except HTTPException as e:
                    raise e
                except Exception as e:
                    logger.error(f"Error executing task {task_function.__name__}: {e}")
                    raise HTTPException(status_code=500, detail="Task execution failed")

            router.add_api_route(path, sync_wrapper, methods=methods)

    def include_router(self, router: APIRouter):
        self.app.include_router(router)
        logger.info(f"Router with prefix {router.prefix} included")

    def get_app(self):
        return self.app
