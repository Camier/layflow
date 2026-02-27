"""Common utilities package.

This package provides shared utilities used across the application:
    - timezone.py: Beijing timezone utilities (beijing_time_now)
    - ids.py: ID generation (generate_uuid, generate_snowflake_id)
    - thesis_urls.py: Thesis URL builders (build_thesis_pdf_url, build_thesis_page_image_url)
    - task_queue.py: Task queue management
    - middlewares.py: FastAPI middleware
    - error_handlers.py: Global error handlers
    - prometheus_metrics.py: Metrics collection
    - types.py: Shared type definitions
    - validation.py: Input validation utilities
    - unoconverter.py: Document conversion (LibreOffice)

Usage:
    from app.common.timezone import beijing_time_now
    from app.common.ids import generate_uuid
    from app.common.thesis_urls import build_thesis_pdf_url
"""

__all__ = []
