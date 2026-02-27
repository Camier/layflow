"""API endpoints package.

This package contains REST API routers and endpoint modules:
    - router.py: Main router that mounts all endpoint modules
    - endpoints/: Individual endpoint modules
        - chat.py: RAG chat endpoints
        - chatflow.py: Workflow chat endpoints
        - workflow.py: Workflow management
        - base.py: Knowledge base management
        - config.py: Configuration endpoints
        - health.py: Health check endpoints
        - kb.py: Knowledge base operations
        - sse.py: Server-sent events
        - eval.py: Evaluation endpoints
        - thesis.py: Thesis-specific endpoints

Usage:
    from app.api.router import api_router
"""

__all__ = []
