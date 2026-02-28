#!/usr/bin/env bash
set -euo pipefail

# run_model_server.sh
#
# Starts the local ColQwen2.5 embedding server used by the backend HTTP embedding client:
# `app/retrieval/get_embedding.py`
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

# shellcheck source=scripts/lib/env.sh
source "${repo_root}/scripts/lib/env.sh"

mamba_env="$(lf_default_mamba_env)"

# Repo policy: always start in the ML env first (or invoke via `micromamba run`).
lf_require_mamba_env_or_die "${mamba_env}" "micromamba run -n ${mamba_env} scripts/run_model_server.sh" "false"

# Avoid importing conflicting user-site packages (e.g., ~/.local transformers)
export PYTHONNOUSERSITE=1

export MODEL_SERVER_HOST="${MODEL_SERVER_HOST:-127.0.0.1}"
export MODEL_SERVER_PORT="${MODEL_SERVER_PORT:-8005}"

# Default weight locations (override if needed)
export COLQWEN_BASE_DIR="${COLQWEN_BASE_DIR:-model_weights/colqwen2.5-base}"
export COLBERT_MODEL_PATH="${COLBERT_MODEL_PATH:-model_weights/colqwen2.5-v0.2}"

exec python -m model_server.app --host "${MODEL_SERVER_HOST}" --port "${MODEL_SERVER_PORT}"
