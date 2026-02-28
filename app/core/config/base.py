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

    This repo keeps `.env` at repository root.
    Support both flattened (`app/`) and legacy (`backend/app`) layouts.
    """
    here = Path(__file__).resolve()

    # Prefer roots that look like a layflow repo.
    for parent in here.parents:
        env_path = parent / ".env"
        if not env_path.exists():
            continue
        if (parent / "app").is_dir():
            return str(env_path)
        if (parent / "backend" / "app").is_dir():
            return str(env_path)

    # Last fallback: nearest parent with .env.
    for parent in here.parents:
        env_path = parent / ".env"
        if env_path.exists():
            return str(env_path)

    return None


def _discover_external_data_root() -> str:
    """Best-effort default for Settings.external_data_root.

    In this workspace, canonical data layout lives under `data/`
    (with legacy fallback `backend/data/`).
    We return an absolute path when available to avoid CWD-dependent behavior.
    """
    here = Path(__file__).resolve()

    for parent in here.parents:
        root_candidate = parent / "data"
        if root_candidate.exists() and root_candidate.is_dir():
            return str(root_candidate)
        legacy_candidate = parent / "backend" / "data"
        if legacy_candidate.exists() and legacy_candidate.is_dir():
            return str(legacy_candidate)

    return ""


def _discover_default_log_file() -> str:
    """Best-effort default for Settings.log_file.

    Prefer an absolute repo-local path so logging does not depend on process CWD:
    `<repo>/data/logs/app.log` (legacy fallback `<repo>/backend/data/logs/app.log`).
    """
    here = Path(__file__).resolve()

    for parent in here.parents:
        if (parent / "app").is_dir():
            return str(parent / "data" / "logs" / "app.log")
        if (parent / "backend" / "app").is_dir():
            return str(parent / "backend" / "data" / "logs" / "app.log")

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
