"""Backend application package.

This package contains the main FastAPI application with:
    - api/: REST endpoints and routers
    - core/: Config, logging, LLM services, RAG pipeline
    - db/: Database clients (MongoDB, Milvus, Redis, MinIO)
    - engine/: Workflow execution engine
    - retrieval/: RAG retrieval and evidence handling
    - common/: Shared utilities and middleware
    - models/: Pydantic domain models
    - workflow_assets/: Workflow templates (SSOT)

Note: This file previously had star imports for backward compatibility.
Those have been removed. Import directly from subpackages:

    # Instead of:
    from app import something

    # Use:
    from app.core.llm import ChatService
    from app.engine.workflow_engine import WorkflowEngine
    from app.retrieval.evidence_ledger import EvidenceLedger
"""

__all__ = []
