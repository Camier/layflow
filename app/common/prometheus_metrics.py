from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    generate_latest,
    CONTENT_TYPE_LATEST,
)
from fastapi import Response
import time

# --- Metrics Definitions ---

# Counters
files_ingested = Counter(
    "layra_ingestion_files_total", "Total files ingested", ["status"]
)

api_requests_total = Counter(
    "layra_api_requests_total",
    "Total API requests",
    ["method", "endpoint", "http_status"],
)

# Histograms
api_request_duration = Histogram(
    "layra_api_request_duration_seconds",
    "API request duration in seconds",
    ["method", "endpoint"],
)

# Gauges (Optional: would need periodic updates)
gpu_memory_usage = Gauge(
    "layra_gpu_memory_usage_bytes", "GPU memory usage in bytes", ["device_id"]
)

# Node execution metrics
node_executions_total = Counter(
    "layra_workflow_node_executions_total",
    "Total workflow node executions by type and status",
    ["node_type", "status"]
)

node_execution_duration = Histogram(
    "layra_workflow_node_execution_duration_seconds",
    "Node execution duration by type",
    ["node_type"],
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0, float('inf')]
)

# Loop metrics
loop_iterations = Counter(
    "layra_workflow_loop_iterations_total",
    "Total loop iterations by node",
    ["node_id"]
)

# Error metrics
node_errors_total = Counter(
    "layra_workflow_node_errors_total",
    "Total node execution errors by type and error_category",
    ["node_type", "error_category"]
)

active_tasks = Gauge("layra_active_tasks", "Number of currently processing tasks")

# --- Utility Functions ---


def get_metrics():
    """Generates the latest metrics for the /metrics endpoint"""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


class PrometheusMiddleware:
    """Simple middleware to instrument FastAPI requests"""

    async def __call__(self, request, call_next):
        method = request.method
        endpoint = request.url.path

        start_time = time.time()

        response = await call_next(request)

        duration = time.time() - start_time
        http_status = response.status_code

        # Update metrics
        api_requests_total.labels(
            method=method, endpoint=endpoint, http_status=http_status
        ).inc()
        api_request_duration.labels(method=method, endpoint=endpoint).observe(duration)

        return response
