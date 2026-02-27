"""
Performance monitoring utilities for workflow execution.

Provides decorators and context managers for measuring execution time
and tracking performance metrics.
"""

import time
from functools import wraps
from typing import Any, Callable, Optional

from .prometheus_metrics import (
    node_execution_duration,
    node_executions_total,
    node_errors_total,
)


def timed_node_execution(node_type: str):
    """
    Decorator to time node execution and record metrics.

    Records execution duration and success/failure counts.

    Args:
        node_type: Type of node being executed (e.g., 'code', 'vlm', 'condition', 'loop')
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def async_wrapper(*args, **kwargs) -> Any:
            start_time = time.time()
            try:
                result = await func(*args, **kwargs)
                execution_time = time.time() - start_time

                # Record successful execution
                node_executions_total.labels(
                    node_type=node_type, status="success"
                ).inc()
                node_execution_duration.labels(node_type=node_type).observe(
                    execution_time
                )

                return result
            except Exception as e:
                execution_time = time.time() - start_time

                # Record failed execution
                error_category = type(e).__name__
                node_executions_total.labels(
                    node_type=node_type, status="failure"
                ).inc()
                node_execution_duration.labels(node_type=node_type).observe(
                    execution_time
                )
                node_errors_total.labels(
                    node_type=node_type, error_category=error_category
                ).inc()

                raise

        return async_wrapper

    return decorator


class NodeTimingContext:
    """
    Context manager for timing node executions.

    Usage:
        with NodeTimingContext('code') as timer:
            # execute node
            timer.record_success()
    """

    def __init__(self, node_type: str):
        self.node_type = node_type
        self.start_time: Optional[float] = None
        self.success_recorded = False

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.start_time is None:
            return

        execution_time = time.time() - self.start_time

        if exc_type is not None:
            # Record failed execution
            error_category = exc_type.__name__
            node_executions_total.labels(
                node_type=self.node_type, status="failure"
            ).inc()
            node_execution_duration.labels(node_type=self.node_type).observe(
                execution_time
            )
            node_errors_total.labels(
                node_type=self.node_type, error_category=error_category
            ).inc()
        elif not self.success_recorded:
            # Record successful execution if not already recorded
            node_executions_total.labels(
                node_type=self.node_type, status="success"
            ).inc()
            node_execution_duration.labels(node_type=self.node_type).observe(
                execution_time
            )

    def record_success(self):
        """Explicitly record a successful execution."""
        if self.start_time is None:
            return

        execution_time = time.time() - self.start_time
        node_executions_total.labels(node_type=self.node_type, status="success").inc()
        node_execution_duration.labels(node_type=self.node_type).observe(execution_time)
        self.success_recorded = True
