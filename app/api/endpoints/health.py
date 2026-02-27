import asyncio
from collections.abc import Awaitable
from typing import Any, TypeVar, cast

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.logging import logger
from app.common.prometheus_metrics import get_metrics

router = APIRouter()

_TValue = TypeVar("_TValue")


async def _await_if_needed(result: _TValue | Awaitable[_TValue]) -> _TValue:
    if isinstance(result, Awaitable):
        return await cast(Awaitable[_TValue], result)
    return result


# Timeout for each dependency check (seconds)
HEALTH_CHECK_TIMEOUT = 2.0


async def _check_mongodb() -> dict[str, Any]:
    """Check MongoDB connectivity via motor client."""
    try:
        from app.db.mongo import mongodb

        if mongodb.client is None:
            return {"status": "unhealthy", "error": "client not initialized"}
        await asyncio.wait_for(
            _await_if_needed(mongodb.client.admin.command("ping")),
            timeout=HEALTH_CHECK_TIMEOUT,
        )
        return {"status": "healthy", "latency_ms": None}
    except asyncio.TimeoutError:
        return {"status": "unhealthy", "error": "timeout"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)[:100]}


async def _check_redis() -> dict[str, Any]:
    """Check Redis connectivity via async redis."""
    try:
        from app.db.redis import redis

        conn = await redis.get_redis_connection(db=0)
        await asyncio.wait_for(
            _await_if_needed(conn.ping()),
            timeout=HEALTH_CHECK_TIMEOUT,
        )
        return {"status": "healthy", "latency_ms": None}
    except asyncio.TimeoutError:
        return {"status": "unhealthy", "error": "timeout"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)[:100]}


async def _check_milvus() -> dict[str, Any]:
    """Check Milvus connectivity via MilvusManager."""
    try:
        from app.db.milvus import milvus_client

        # Run synchronous health_check in executor to avoid blocking
        loop = asyncio.get_event_loop()
        is_healthy = await asyncio.wait_for(
            loop.run_in_executor(None, milvus_client.health_check),
            timeout=HEALTH_CHECK_TIMEOUT,
        )
        if is_healthy:
            return {"status": "healthy", "latency_ms": None}
        return {"status": "unhealthy", "error": "health_check returned False"}
    except asyncio.TimeoutError:
        return {"status": "unhealthy", "error": "timeout"}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)[:100]}


@router.get(
    "/check",
    response_model=dict,
    summary="Liveness probe",
    description="Simple health check that returns UP if the service is running. Used for Kubernetes liveness probes.",
)
async def health_check():
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"status": "UP", "details": "All systems operational"},
    )


@router.get(
    "/ready",
    response_model=dict,
    summary="Readiness probe",
    description="Deep health check verifying MongoDB, Redis, and Milvus connectivity. Returns 503 if any critical dependency is unhealthy.",
)
async def readiness_check():
    """
    Deep health check that verifies all dependencies are accessible.
    Returns structured JSON with individual service status.

    Used as Kubernetes readiness probe - only return 200 if all critical
    dependencies are healthy.
    """
    checks = {}

    # Run all checks concurrently for faster response
    results = await asyncio.gather(
        _check_mongodb(),
        _check_redis(),
        _check_milvus(),
        return_exceptions=True,
    )

    service_names = ["mongodb", "redis", "milvus"]

    for name, result in zip(service_names, results):
        if isinstance(result, Exception):
            checks[name] = {"status": "unhealthy", "error": str(result)[:100]}
        else:
            checks[name] = result

    # Determine overall status
    unhealthy_count = sum(1 for c in checks.values() if c["status"] == "unhealthy")
    if unhealthy_count == 0:
        overall_status = "healthy"
        http_status = status.HTTP_200_OK
    elif unhealthy_count < len(checks):
        overall_status = "degraded"
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE
    else:
        overall_status = "unhealthy"
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE

    logger.info(
        f"Readiness check: {overall_status} ({unhealthy_count}/{len(checks)} unhealthy)"
    )

    return JSONResponse(
        status_code=http_status,
        content={
            "status": overall_status,
            "checks": checks,
        },
    )


@router.get(
    "/metrics",
    summary="Prometheus metrics",
    description="Returns Prometheus-formatted metrics for monitoring and observability.",
)
async def metrics():
    return get_metrics()
