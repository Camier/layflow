"""Workflow and infrastructure configuration settings."""

_pydantic = __import__("pydantic")
Field = _pydantic.Field


class WorkflowSettings:
    """Workflow engine and infrastructure settings."""

    # Sandbox settings
    sandbox_shared_volume: str = "/app/sandbox_workspace"

    # LLM proxy settings
    litellm_proxy_url: str = Field(
        default="",
        description="Optional OpenAI-compatible proxy base URL.",
    )
    litellm_master_key: str = Field(
        default="",
        description="Optional LiteLLM master key.",
    )

    # Server settings
    server_ip: str = "http://localhost"
    single_tenant_mode: bool = True
    default_username: str = "miko"
    allowed_origins: str = Field(
        default="",
        description="Comma-separated list of allowed CORS origins.",
    )

    # MCP settings
    mcp_server_presets_json: str = Field(
        default="",
        description="Optional JSON for workflow MCP presets.",
    )

    # Unoserver settings
    unoserver_instances: int = 1
    unoserver_host: str = "unoserver"
    unoserver_base_port: int = 2003
