"""Base application settings and discovery utilities."""

import importlib
import logging
from pathlib import Path

_pydantic = importlib.import_module("pydantic")
_pydantic_settings = importlib.import_module("pydantic_settings")

Field = _pydantic.Field
BaseSettings = _pydantic_settings.BaseSettings

logger = logging.getLogger(__name__)


def _discover_env_file() -> str | None:
    """Find a usable .env file path for local/dev runs.

    This repo keeps `.env` at the repository root (sibling of `backend/`).
    We intentionally resolve only that layout so runtime behavior stays explicit.
    """
    here = Path(__file__).resolve()

    # Prefer a repo root that actually contains `backend/`.
    for parent in here.parents:
        env_path = parent / ".env"
        if not env_path.exists():
            continue
        if (parent / "backend").is_dir():
            return str(env_path)

    return None


def _discover_external_data_root() -> str:
    """Best-effort default for Settings.external_data_root.

    In this workspace, the canonical data layout lives under `backend/data/`.
    We return an absolute path when available to avoid CWD-dependent behavior.
    """
    here = Path(__file__).resolve()

    # backend/app/core/config/ -> parents[3] == backend/
    backend_dir = here.parents[3] if len(here.parents) >= 4 else None
    if backend_dir:
        candidate = backend_dir / "data"
        if candidate.exists() and candidate.is_dir():
            return str(candidate)

    return ""


def _discover_default_log_file() -> str:
    """Best-effort default for Settings.log_file.

    Prefer an absolute backend-local path so logging does not depend on process CWD:
    `<repo>/backend/data/logs/app.log`.
    """
    here = Path(__file__).resolve()

    # backend/app/core/config/ -> parents[3] == backend/
    backend_dir = here.parents[3] if len(here.parents) >= 4 else None
    if backend_dir:
        return str(backend_dir / "data" / "logs" / "app.log")

    # Conservative fallback when repository layout cannot be inferred.
    return "data/logs/app.log"


_DEFAULT_ENV_FILE = _discover_env_file()


class BaseAppSettings(BaseSettings):
    """Base application settings shared across all config modules."""

    api_version_url: str = "/api/v1"
    max_workers: int = 10
    log_level: str = "INFO"
    log_file: str = Field(default_factory=_discover_default_log_file)
    debug_mode: bool = False

    model_config = {
        "extra": "ignore",
        **(
            {"env_file": _DEFAULT_ENV_FILE, "env_file_encoding": "utf-8"}
            if _DEFAULT_ENV_FILE
            else {}
        ),
    }
