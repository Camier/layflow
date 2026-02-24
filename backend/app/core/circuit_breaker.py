"""
Circuit breaker pattern for external service calls.
Prevents cascading failures when external services are unavailable.
"""

import asyncio
from functools import wraps
from typing import Any, Awaitable, Callable, Optional, TypeVar, cast
from circuitbreaker import circuit, CircuitBreakerError

from app.core.logging import logger


class CircuitBreakerConfig:
    """Configuration for circuit breakers."""

    # Default thresholds
    DEFAULT_FAILURE_THRESHOLD = 5
    DEFAULT_RECOVERY_TIMEOUT = 60  # seconds
    DEFAULT_EXPECTED_EXCEPTION = Exception

    # Service-specific configs
    EMBEDDING_SERVICE = {
        "failure_threshold": 5,
        "recovery_timeout": 60,
        "expected_exception": Exception,
    }

    LLM_SERVICE = {
        "failure_threshold": 5,
        "recovery_timeout": 60,
        "expected_exception": Exception,
    }

    VECTOR_DB_SERVICE = {
        "failure_threshold": 3,
        "recovery_timeout": 30,
        "expected_exception": Exception,
    }

    MONGODB_SERVICE = {
        "failure_threshold": 5,
        "recovery_timeout": 45,
        "expected_exception": Exception,
    }


CBFunc = TypeVar("CBFunc", bound=Callable[..., Any])


def create_circuit_breaker(
    name: str,
    failure_threshold: int = 5,
    recovery_timeout: int = 60,
    expected_exception: Optional[type] = None,
):
    """
    Create a circuit breaker decorator.

    Args:
        name: Circuit breaker name for logging
        failure_threshold: Number of failures before opening circuit
        recovery_timeout: Seconds to wait before attempting recovery
        expected_exception: Exception type that triggers failure

    Returns:
        Circuit breaker decorator
    """

    def decorator(func: CBFunc) -> CBFunc:
        # Create the circuit breaker
        cb = cast(
            Callable[..., Any],
            circuit(
                failure_threshold=failure_threshold,
                recovery_timeout=recovery_timeout,
                expected_exception=expected_exception or Exception,
                name=name,
            )(func),
        )

        @wraps(cb)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            """Wrapper for async functions."""
            try:
                cb_awaitable = cast(Callable[..., Awaitable[Any]], cb)
                return await cb_awaitable(*args, **kwargs)
            except CircuitBreakerError as e:
                logger.error(
                    f"Circuit breaker '{name}' is OPEN - rejecting request. "
                    f"Service unavailable. Error: {e}"
                )
                raise Exception(
                    "Service temporarily unavailable due to repeated failures. "
                    "Please try again later."
                ) from e
            except Exception as e:
                logger.error(f"Circuit breaker '{name}' captured exception: {e}")
                raise

        @wraps(cb)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            """Wrapper for sync functions."""
            try:
                return cb(*args, **kwargs)
            except CircuitBreakerError as e:
                logger.error(
                    f"Circuit breaker '{name}' is OPEN - rejecting request. "
                    f"Service unavailable. Error: {e}"
                )
                raise Exception(
                    "Service temporarily unavailable due to repeated failures. "
                    "Please try again later."
                ) from e
            except Exception as e:
                logger.error(f"Circuit breaker '{name}' captured exception: {e}")
                raise

        # Return appropriate wrapper based on whether function is async
        if asyncio.iscoroutinefunction(func):
            return cast(CBFunc, async_wrapper)
        return cast(CBFunc, sync_wrapper)

    return decorator


# Pre-configured circuit breakers for common services


def embedding_service_circuit(func: CBFunc) -> CBFunc:
    """Circuit breaker for embedding service calls."""
    config = CircuitBreakerConfig.EMBEDDING_SERVICE
    return create_circuit_breaker(
        name="embedding_service",
        failure_threshold=config["failure_threshold"],
        recovery_timeout=config["recovery_timeout"],
        expected_exception=config["expected_exception"],
    )(func)


def llm_service_circuit(func: CBFunc) -> CBFunc:
    """Circuit breaker for LLM service calls."""
    config = CircuitBreakerConfig.LLM_SERVICE
    return create_circuit_breaker(
        name="llm_service",
        failure_threshold=config["failure_threshold"],
        recovery_timeout=config["recovery_timeout"],
        expected_exception=config["expected_exception"],
    )(func)


def vector_db_circuit(func: CBFunc) -> CBFunc:
    """Circuit breaker for vector database calls."""
    config = CircuitBreakerConfig.VECTOR_DB_SERVICE
    return create_circuit_breaker(
        name="vector_db",
        failure_threshold=config["failure_threshold"],
        recovery_timeout=config["recovery_timeout"],
        expected_exception=config["expected_exception"],
    )(func)


def mongodb_circuit(func: CBFunc) -> CBFunc:
    """Circuit breaker for MongoDB calls."""
    config = CircuitBreakerConfig.MONGODB_SERVICE
    return create_circuit_breaker(
        name="mongodb",
        failure_threshold=config["failure_threshold"],
        recovery_timeout=config["recovery_timeout"],
        expected_exception=config["expected_exception"],
    )(func)


class CircuitBreakerManager:
    """
    Manager for circuit breaker state monitoring and control.
    """

    @staticmethod
    def get_circuit_state(name: str) -> str:
        """Get current state of a circuit breaker."""
        # This would need to access the circuit breaker registry
        # For now, return a placeholder
        return "unknown"

    @staticmethod
    def reset_circuit(name: str):
        """Force reset a circuit breaker to closed state."""
        # This would need to access the circuit breaker registry
        logger.warning(f"Manual reset requested for circuit breaker: {name}")
        pass

    @staticmethod
    def open_circuit(name: str):
        """Force open a circuit breaker."""
        logger.warning(f"Manual open requested for circuit breaker: {name}")
        pass


# Global circuit breaker manager instance
circuit_breaker_manager = CircuitBreakerManager()
