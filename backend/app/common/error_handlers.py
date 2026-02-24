from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from app.core.logging import logger


# 错误处理
async def http_exception_handler(request: Request, exc: HTTPException):
    logger.error(f"HTTP Exception: {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={"message": exc.detail},
    )


async def general_exception_handler(request: Request, exc: Exception):
    logger.exception(
        "Unexpected error processing %s %s", request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={"message": "An unexpected error occurred."},
    )


async def app_error_handler(request: Request, exc: Exception):
    from app.core.exceptions import AppError

    if not isinstance(exc, AppError):
        return await general_exception_handler(request, exc)
    logger.warning(
        "%s on %s %s: %s", exc.error_type, request.method, request.url.path, exc.message
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_type": exc.error_type,
            "detail": exc.message,
            "status_code": exc.status_code,
        },
    )
