#!/usr/bin/env bash
set -euo pipefail

# run_model_server.sh
#
# Starts the local ColQwen2.5 embedding server used by the backend HTTP embedding client:
# `backend/app/rag/get_embedding.py`
#
# Requirements:
# - micromamba env `layflow-ml` (or override via LAYFLOW_MAMBA_ENV)
# - model weights under `model_weights/`
#
# Usage:
#   scripts/run_model_server.sh
#   MODEL_SERVER_PORT=8010 scripts/run_model_server.sh

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

if ! command -v micromamba >/dev/null 2>&1; then
  echo "micromamba not found on PATH; this script is intended for the existing mamba env." >&2
  exit 1
fi

mamba_env="${LAYFLOW_MAMBA_ENV:-layflow-ml}"

_is_in_mamba_env() {
  local expected_env="$1"

  if [[ "${CONDA_DEFAULT_ENV:-}" == "${expected_env}" ]]; then
    return 0
  fi
  if [[ "${MAMBA_DEFAULT_ENV:-}" == "${expected_env}" ]]; then
    return 0
  fi
  if [[ -n "${CONDA_PREFIX:-}" ]]; then
    if [[ "$(basename "${CONDA_PREFIX}")" == "${expected_env}" ]]; then
      return 0
    fi
  fi
  return 1
}

# Repo policy: always start in the ML env first (or invoke via `micromamba run`).
if ! _is_in_mamba_env "${mamba_env}"; then
  echo "ERROR: Not running inside micromamba env '${mamba_env}'." >&2
  echo "Start here (recommended):" >&2
  echo "  scripts/shell_ml.sh" >&2
  echo "Or run non-interactively:" >&2
  echo "  micromamba run -n ${mamba_env} scripts/run_model_server.sh" >&2
  exit 1
fi

# Avoid importing conflicting user-site packages (e.g., ~/.local transformers)
export PYTHONNOUSERSITE=1

export MODEL_SERVER_HOST="${MODEL_SERVER_HOST:-127.0.0.1}"
export MODEL_SERVER_PORT="${MODEL_SERVER_PORT:-8005}"

# Default weight locations (override if needed)
export COLQWEN_BASE_DIR="${COLQWEN_BASE_DIR:-model_weights/colqwen2.5-base}"
export COLBERT_MODEL_PATH="${COLBERT_MODEL_PATH:-model_weights/colqwen2.5-v0.2}"

exec python -m model_server.app --host "${MODEL_SERVER_HOST}" --port "${MODEL_SERVER_PORT}"
