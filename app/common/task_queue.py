import json
import asyncio
import time
from collections.abc import Awaitable
from typing import Any, Dict, Optional, TypeVar, cast
from functools import wraps
from pydantic import BaseModel, ValidationError
from redis.exceptions import ResponseError

from app.core.logging import logger
from app.db.redis import redis
from app.retrieval.utils import process_file, update_task_progress
from app.common.timezone import beijing_time_now
from app.engine.workflow_engine import WorkflowEngine
from app.engine.canonical.events import create_workflow_event
from app.engine.canonical.execution_service import (
    TriggerSource,
    WorkflowExecutionService,
)

_TValue = TypeVar("_TValue")


async def _await_if_needed(result: _TValue | Awaitable[_TValue]) -> _TValue:
    if isinstance(result, Awaitable):
        return await cast(Awaitable[_TValue], result)
    return result


# Configuration
STREAM_KEY = "task_queue"
DLQ_KEY = "task_queue:dlq"
GROUP_NAME = "task_consumer_group"
CONSUMER_NAME = "worker-1"
IDEMPOTENCY_TTL = 86400  # 24 hours
MAX_CONCURRENT = 10  # Increased from 5 to 10 for higher throughput
MAX_RETRIES = 3
INITIAL_DELAY = 1  # seconds
BACKOFF = 2  # exponential backoff multiplier


def retry(
    max_attempts=MAX_RETRIES,
    initial_delay=INITIAL_DELAY,
    backoff=BACKOFF,
    exceptions=(Exception,),
):
    """Retry decorator with exponential backoff."""

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            attempts = 0
            delay = initial_delay
            while attempts < max_attempts:
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    attempts += 1
                    if attempts >= max_attempts:
                        raise
                    logger.warning(
                        f"Attempt {attempts}/{max_attempts} failed for {func.__name__}: {e}. "
                        f"Retrying in {delay}s"
                    )
                    await asyncio.sleep(delay)
                    delay *= backoff

        return wrapper

    return decorator


class FileTaskMessage(BaseModel):
    """Schema for file processing task messages."""

    task_id: str
    username: str
    knowledge_db_id: str
    file_meta: dict
    type: str = "file_processing"


class WorkflowTaskMessage(BaseModel):
    """Schema for workflow task messages."""

    type: str  # workflow, debug_resume, input_resume
    task_id: str
    username: str
    workflow_data: dict


class TaskQueueManager:
    """
    Unified task queue manager using Redis Streams replacing Kafka.
    Features:
    - 1:1 behavioral port of Kafka implementation
    - Manual XACK AFTER processing
    - Retry with exponential backoff
    - Dead Letter Queue (DLQ) for failed messages
    - Idempotency checking
    - Message validation
    - Concurrency control (Semaphore)
    - Metrics tracking
    - Crash recovery via XPENDING/XCLAIM
    """

    def __init__(self):
        self.semaphore = asyncio.Semaphore(MAX_CONCURRENT)
        self.processing_tasks = set()
        self._start_time = time.time()
        self._running = False
        self._recovery_task = None
        self.metrics = {
            "processed": 0,
            "failed": 0,
            "dlq_sent": 0,
            "retries": 0,
            "avg_process_time_ms": 0,
            "messages_consumed": 0,
            "last_processed_at": None,
        }

    # --- Producer Methods ---

    async def send_embedding_task(
        self,
        task_id: str,
        username: str,
        knowledge_db_id: str,
        file_meta: dict,
    ):
        """Send file embedding task to Redis Stream."""
        message = {
            "task_id": task_id,
            "username": username,
            "knowledge_db_id": knowledge_db_id,
            "file_meta": file_meta,
            "type": "file_processing",
        }

        try:
            redis_conn = await redis.get_task_connection()
            # MAXLEN ~ 10000 to prevent unbounded growth
            await redis_conn.xadd(
                STREAM_KEY,
                {"payload": json.dumps(message)},
                maxlen=10000,
                approximate=True,
            )
            logger.info(f"Task {task_id} message sent to task queue: {message}")
        except Exception as e:
            logger.error(f"Error sending message to task queue: {e}")
            raise

    async def send_workflow_task(
        self,
        task_id: str,
        username: str,
        workflow_data: dict,
        debug_resume: bool = False,
        input_resume: bool = False,
    ):
        """Send workflow task to Redis Stream."""
        if debug_resume:
            workflow_type = "debug_resume"
        elif input_resume:
            workflow_type = "input_resume"
        else:
            workflow_type = "workflow"

        message = {
            "type": workflow_type,
            "task_id": task_id,
            "username": username,
            "workflow_data": workflow_data,
        }

        try:
            redis_conn = await redis.get_task_connection()
            # MAXLEN ~ 10000 to prevent unbounded growth
            await redis_conn.xadd(
                STREAM_KEY,
                {"payload": json.dumps(message)},
                maxlen=10000,
                approximate=True,
            )
            logger.info(
                f"Workflow task {task_id} message sent to task queue: type={workflow_type}"
            )
        except Exception as e:
            logger.error(f"Error sending workflow message to task queue: {e}")
            raise

    # --- Consumer Methods ---

    async def stop(self):
        """Gracefully stop consumer."""
        self._running = False
        if self._recovery_task:
            self._recovery_task.cancel()
            try:
                await self._recovery_task
            except asyncio.CancelledError:
                pass

        if self.processing_tasks:
            logger.info(
                f"Waiting for {len(self.processing_tasks)} active tasks to complete..."
            )
            await asyncio.gather(*self.processing_tasks, return_exceptions=True)

        logger.info("Task queue consumer stopped")

    async def send_to_dlq(
        self,
        entry_id: str,
        payload: dict,
        error: Exception,
        original_stream: str = STREAM_KEY,
    ):
        """Send failed message to Dead Letter Queue stream."""
        dlq_message = {
            "original_stream": original_stream,
            "original_id": entry_id,
            "error": str(error),
            "error_type": type(error).__name__,
            "error_traceback": self._get_traceback_str(error),
            "timestamp": str(beijing_time_now()),
            "retry_count": self.metrics["failed"],
            "payload": json.dumps(payload),
        }
        try:
            redis_conn = await redis.get_task_connection()
            # MAXLEN ~ 1000 for DLQ
            await _await_if_needed(
                redis_conn.xadd(
                    DLQ_KEY,
                    cast(dict, dlq_message),
                    maxlen=1000,
                    approximate=True,
                )
            )
            self.metrics["dlq_sent"] += 1
            logger.warning(
                f"Message sent to DLQ: stream={DLQ_KEY}, "
                f"original_id={entry_id}, error={error}"
            )
        except Exception as e:
            logger.error(f"Failed to send message to DLQ: {e}")

    def _get_traceback_str(self, error: Exception) -> str:
        """Get traceback string for error."""
        import traceback

        return "".join(
            traceback.format_exception(type(error), error, error.__traceback__)
        )

    def _get_idempotency_key(self, message: dict) -> str:
        msg_type = message.get("type")
        task_id = message.get("task_id", "unknown")
        if msg_type in ("workflow", "debug_resume", "input_resume"):
            return task_id

        file_meta = message.get("file_meta") or {}
        file_id = file_meta.get("file_id")
        if file_id:
            return f"file:{file_id}"
        minio_filename = file_meta.get("minio_filename")
        if minio_filename:
            return f"file:{minio_filename}"
        return f"file_task:{task_id}"

    async def is_duplicate(self, idempotency_key: str) -> bool:
        """Check if idempotency key has already been processed."""
        redis_conn = await redis.get_task_connection()
        return await redis_conn.exists(f"processed:{idempotency_key}")

    async def mark_processed(self, idempotency_key: str):
        """Mark idempotency key as processed."""
        redis_conn = await redis.get_task_connection()
        await redis_conn.set(f"processed:{idempotency_key}", "1", ex=IDEMPOTENCY_TTL)

    async def validate_message(self, message: dict) -> tuple[bool, Optional[BaseModel]]:
        """Validate message against schemas. Returns (is_valid, validated_model)."""
        msg_type = message.get("type")

        if msg_type in ("workflow", "debug_resume", "input_resume"):
            try:
                return True, WorkflowTaskMessage(**message)
            except ValidationError as e:
                logger.error(f"Workflow message validation failed: {e}")
                return False, None
        else:
            try:
                return True, FileTaskMessage(**message)
            except ValidationError as e:
                logger.error(f"File task message validation failed: {e}")
                return False, None

    @retry(max_attempts=MAX_RETRIES, initial_delay=INITIAL_DELAY, backoff=BACKOFF)
    async def process_file_task(self, message: dict):
        """Process file task with retry."""
        task_id = message["task_id"]
        username = message["username"]
        knowledge_db_id = message["knowledge_db_id"]
        file_meta = message["file_meta"]

        redis_conn = await redis.get_task_connection()
        await update_task_progress(
            redis_conn,
            task_id,
            "processing",
            f"Processing {file_meta['original_filename']}...",
        )

        await process_file(
            redis=redis_conn,
            task_id=task_id,
            username=username,
            knowledge_db_id=knowledge_db_id,
            file_meta=file_meta,
        )

    async def process_workflow_task(
        self, message: dict, debug_resume=False, input_resume=False
    ):
        """Process workflow task."""
        task_id = message["task_id"]
        workflow_data = message["workflow_data"]
        execution_service = WorkflowExecutionService()

        if debug_resume or input_resume:
            resume_mode = "debug" if debug_resume else "input"
            envelope = execution_service.resume(
                task_id=task_id,
                username=message["username"],
                workflow_data=workflow_data,
                source=TriggerSource.QUEUE,
                mode=resume_mode,
            )
        else:
            envelope = execution_service.execute(
                task_id=task_id,
                username=message["username"],
                workflow_data=workflow_data,
                source=TriggerSource.QUEUE,
            )

        workflow_data = envelope.workflow_data
        redis_conn = await redis.get_task_connection()

        try:
            # Check if workflow was canceled
            exists = await _await_if_needed(
                redis_conn.exists(f"workflow:{task_id}:operator")
            )
            if exists:
                status = await _await_if_needed(
                    redis_conn.hget(f"workflow:{task_id}:operator", "status")
                )
                if status in ["canceling", "canceled", b"canceling", b"canceled"]:
                    await _await_if_needed(
                        redis_conn.xadd(
                            f"workflow:events:{task_id}",
                            cast(
                                Dict[Any, Any],
                                create_workflow_event(
                                    status="canceled",
                                    result="",
                                    error="Workflow canceled by user",
                                    source="queue",
                                    task_id=task_id,
                                ).to_redis_fields(),
                            ),
                        )
                    )
                    logger.info(f"Skipping canceled workflow: {task_id}")
                    return

            await _await_if_needed(
                redis_conn.hset(f"workflow:{task_id}", "status", "running")
            )
            await _await_if_needed(
                redis_conn.xadd(
                    f"workflow:events:{task_id}",
                    cast(
                        Dict[Any, Any],
                        create_workflow_event(
                            status="running",
                            result="",
                            error="",
                            source="queue",
                            task_id=task_id,
                        ).to_redis_fields(),
                    ),
                )
            )

            async with WorkflowEngine(
                username=message["username"],
                nodes=workflow_data["nodes"],
                edges=workflow_data["edges"],
                global_variables=workflow_data["global_variables"],
                start_node=workflow_data["start_node"],
                task_id=task_id,
                breakpoints=workflow_data["breakpoints"],
                user_message=workflow_data["user_message"],
                parent_id=workflow_data["parent_id"],
                temp_db_id=workflow_data["temp_db_id"],
                chatflow_id=workflow_data["chatflow_id"],
                docker_image_use=workflow_data["docker_image_use"],
                need_save_image=workflow_data["need_save_image"],
            ) as engine:
                if debug_resume or input_resume:
                    if await engine.load_state():
                        logger.info(f"Resuming workflow {task_id} from saved state")
                    else:
                        raise ValueError("Workflow expired!")

                graph_result = engine.get_graph()
                if not graph_result[0]:
                    raise ValueError(graph_result[-1])

                await engine.start(debug_resume, input_resume)

                await _await_if_needed(
                    cast(Any, redis_conn.hset)(
                        f"workflow:{task_id}",
                        mapping={
                            "status": "completed",
                            "result": json.dumps(engine.context),
                            "end_time": str(beijing_time_now()),
                        },
                    )
                )

                if engine.break_workflow:
                    await engine.save_state()
                    workflow_status = "pause"
                elif engine.break_workflow_get_input:
                    await engine.save_state()
                    workflow_status = "vlm_input"
                else:
                    workflow_status = "completed"

                await _await_if_needed(
                    redis_conn.xadd(
                        f"workflow:events:{task_id}",
                        cast(
                            Dict[Any, Any],
                            create_workflow_event(
                                status=workflow_status,
                                result=engine.context,
                                error="",
                                source="queue",
                                task_id=task_id,
                            ).to_redis_fields(),
                        ),
                    )
                )

        except Exception as e:
            await _await_if_needed(
                cast(Any, redis_conn.hset)(
                    name=f"workflow:{task_id}",
                    mapping={
                        "status": "failed",
                        "error": str(e),
                        "end_time": str(beijing_time_now()),
                    },
                )
            )
            await _await_if_needed(
                redis_conn.xadd(
                    f"workflow:events:{task_id}",
                    cast(
                        Dict[Any, Any],
                        create_workflow_event(
                            status="failed",
                            result="",
                            error=str(e),
                            source="queue",
                            task_id=task_id,
                        ).to_redis_fields(),
                    ),
                )
            )
            logger.exception(f"Workflow task failed: {task_id} - {e}")
            raise

        finally:
            pipeline = redis_conn.pipeline()
            pipeline.expire(f"workflow:{task_id}", 3600)
            pipeline.expire(f"workflow:{task_id}:nodes", 3600)
            pipeline.expire(f"workflow:events:{task_id}", 3600)
            pipeline.expire(f"workflow:{task_id}:operator", 3600)
            await _await_if_needed(pipeline.execute())

    async def _process_single_message(self, entry_id: str, fields: dict) -> bool:
        """Process a single message with full error handling. Returns True if successful."""
        start_time = time.time()
        redis_conn = await redis.get_task_connection()
        message = None

        try:
            # Extract payload
            raw_payload = fields.get("payload")
            if not raw_payload:
                raise ValueError("Missing payload in stream message")

            message = json.loads(raw_payload)
            task_id = message.get("task_id", "unknown")
            idempotency_key = self._get_idempotency_key(message)

            # Check idempotency
            if await self.is_duplicate(idempotency_key):
                logger.info(f"Skipping duplicate task: {idempotency_key}")
                # Acknowledge to remove from pending list
                await redis_conn.xack(STREAM_KEY, GROUP_NAME, entry_id)
                return True

            # Validate message
            is_valid, validated = await self.validate_message(message)
            if not is_valid:
                # Invalid message - send to DLQ and XACK (skip permanently)
                await self.send_to_dlq(
                    entry_id, message, ValueError("Invalid message format")
                )
                await redis_conn.xack(STREAM_KEY, GROUP_NAME, entry_id)
                return True

            # Process based on message type
            msg_type = message.get("type")
            if msg_type in ("workflow", "debug_resume", "input_resume"):
                await self.process_workflow_task(
                    message,
                    debug_resume=(msg_type == "debug_resume"),
                    input_resume=(msg_type == "input_resume"),
                )
            else:
                await self.process_file_task(message)

            # Mark as processed
            await self.mark_processed(idempotency_key)

            # Acknowledge completion
            await redis_conn.xack(STREAM_KEY, GROUP_NAME, entry_id)

            # Update metrics
            self.metrics["processed"] += 1
            self.metrics["messages_consumed"] += 1
            self.metrics["last_processed_at"] = str(beijing_time_now())

            process_time = (time.time() - start_time) * 1000
            self._update_avg_process_time(process_time)

            logger.info(
                f"Successfully processed task: {task_id} in {process_time:.2f}ms"
            )
            return True

        except ValidationError as e:
            # Invalid message - skip and send to DLQ
            logger.error(f"Message validation failed: {e}")
            if message:
                await self.send_to_dlq(entry_id, message, e)
            await redis_conn.xack(STREAM_KEY, GROUP_NAME, entry_id)
            self.metrics["failed"] += 1
            return True

        except Exception as e:
            # Processing failed - will be retried or sent to DLQ
            self.metrics["failed"] += 1
            logger.exception(f"Processing failed for message {entry_id}: {e}")
            # If we reach here, retries in decorators failed. Send to DLQ and XACK.
            if message:
                await self.send_to_dlq(entry_id, message, e)
            else:
                await self.send_to_dlq(entry_id, {"raw_fields": fields}, e)

            await redis_conn.xack(STREAM_KEY, GROUP_NAME, entry_id)
            return True

    def _update_avg_process_time(self, new_time_ms: float):
        """Update rolling average of processing time."""
        n = self.metrics["processed"]
        if n > 0:
            self.metrics["avg_process_time_ms"] = (
                self.metrics["avg_process_time_ms"] * (n - 1) + new_time_ms
            ) / n

    async def _process_with_semaphore(self, entry_id: str, fields: dict):
        """Process message with concurrency control."""
        async with self.semaphore:
            try:
                await self._process_single_message(entry_id, fields)
            except Exception as e:
                logger.exception(f"Task processing failed for {entry_id}: {e}")
            finally:
                self.processing_tasks.discard(asyncio.current_task())

    async def _recover_pending_messages(self):
        """Recover pending messages (PEL) that were not acknowledged."""
        logger.info("Starting pending message recovery task")
        redis_conn = await redis.get_task_connection()

        while self._running:
            try:
                # Check PEL for messages idle > 5 minutes
                pending = await redis_conn.xpending_range(
                    STREAM_KEY, GROUP_NAME, min="-", max="+", count=10
                )

                if not pending:
                    await asyncio.sleep(60)
                    continue

                for msg in pending:
                    # msg format: {'message_id': '...', 'consumer': '...', 'time_since_delivered': int, 'times_delivered': int}
                    entry_id = msg["message_id"]
                    idle_time = msg["time_since_delivered"]

                    if idle_time > 300000:  # 5 minutes
                        logger.warning(
                            f"Claiming idle message {entry_id} (idle {idle_time}ms)"
                        )
                        # Claim and receive the message
                        claimed = await redis_conn.xclaim(
                            STREAM_KEY,
                            GROUP_NAME,
                            CONSUMER_NAME,
                            min_idle_time=300000,
                            message_ids=[entry_id],
                        )

                        if claimed:
                            for cid, cfields in claimed:
                                task = asyncio.create_task(
                                    self._process_with_semaphore(cid, cfields)
                                )
                                self.processing_tasks.add(task)
                                task.add_done_callback(self.processing_tasks.discard)

                await asyncio.sleep(60)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in recovery task: {e}")
                await asyncio.sleep(60)

    async def consume_messages(self):
        """Main message consumption loop with hardening."""
        self._running = True
        redis_conn = await redis.get_task_connection()

        # Ensure consumer group exists
        try:
            await redis_conn.xgroup_create(
                STREAM_KEY, GROUP_NAME, id="0", mkstream=True
            )
            logger.info(f"Created consumer group {GROUP_NAME} for stream {STREAM_KEY}")
        except ResponseError as e:
            if "BUSYGROUP" in str(e):
                logger.info(f"Consumer group {GROUP_NAME} already exists")
            else:
                logger.error(f"Failed to create consumer group: {e}")
                raise

        # Start recovery task
        self._recovery_task = asyncio.create_task(self._recover_pending_messages())

        logger.info(f"Starting task queue consumer for stream: {STREAM_KEY}")

        try:
            while self._running:
                # Check concurrent limit
                if len(self.processing_tasks) >= MAX_CONCURRENT:
                    done, self.processing_tasks = await asyncio.wait(
                        self.processing_tasks, return_when=asyncio.FIRST_COMPLETED
                    )

                # Read new messages
                try:
                    # BLOCK 2000ms, batch fetch up to 10 messages for throughput
                    response = await redis_conn.xreadgroup(
                        GROUP_NAME,
                        CONSUMER_NAME,
                        {STREAM_KEY: ">"},
                        count=10,
                        block=2000,
                    )

                    if response:
                        for stream, messages in response:
                            for entry_id, fields in messages:
                                task = asyncio.create_task(
                                    self._process_with_semaphore(entry_id, fields)
                                )
                                self.processing_tasks.add(task)
                                task.add_done_callback(self.processing_tasks.discard)

                except Exception as e:
                    logger.error(f"Error reading from stream: {e}")
                    await asyncio.sleep(1)  # Prevent tight loop on error

        except asyncio.CancelledError:
            logger.info("Task queue consumer cancelled")
            await self.stop()
            raise
        except Exception as e:
            logger.exception(f"Consumer loop error: {e}")
            await self.stop()
            raise

    def get_metrics(self) -> dict:
        """Get consumer metrics."""
        uptime = time.time() - self._start_time
        return {
            **self.metrics,
            "uptime_seconds": round(uptime, 2),
            "active_tasks": len(self.processing_tasks),
            "concurrency_limit": MAX_CONCURRENT,
            "timestamp": str(beijing_time_now()),
        }

    async def get_health_status(self) -> dict:
        """Get consumer health status."""
        try:
            redis_conn = await redis.get_task_connection()

            # Check stream info
            try:
                info = await redis_conn.xinfo_stream(STREAM_KEY)
                stream_length = info.get("length", 0)
            except ResponseError:
                stream_length = 0

            # Check group info
            try:
                groups = await redis_conn.xinfo_groups(STREAM_KEY)
                group_info = next((g for g in groups if g["name"] == GROUP_NAME), {})
                pending_count = group_info.get("pending", 0)
            except ResponseError:
                pending_count = 0

            return {
                "status": "healthy",
                "stream_length": stream_length,
                "pending_count": pending_count,
                "metrics": self.get_metrics(),
            }
        except Exception as e:
            return {"status": "unhealthy", "error": str(e)}


# Global instance
task_queue_manager = TaskQueueManager()
