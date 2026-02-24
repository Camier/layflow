#!/usr/bin/env bash
set -euo pipefail

# Open an interactive zsh running inside the configured micromamba environment.
#
# This is the simplest way to enforce the repo policy:
# "start in the ML env first, then run commands".
#
# Usage:
#   scripts/shell_ml.sh
#   LAYFLOW_MAMBA_ENV=layflow-ml scripts/shell_ml.sh
#
# Notes:
# - This does not require `micromamba activate`; it launches a zsh *within* the env.
# - We default to `zsh` because this host's default shell is zsh (see AGENTS.md).

env_name="${LAYFLOW_MAMBA_ENV:-layflow-ml}"

if ! command -v micromamba >/dev/null 2>&1; then
  echo "ERROR: micromamba not found on PATH." >&2
  exit 1
fi

# Avoid importing conflicting user-site packages (e.g., ~/.local transformers / pytest).
export PYTHONNOUSERSITE="${PYTHONNOUSERSITE:-1}"

exec micromamba run -n "${env_name}" zsh -i
