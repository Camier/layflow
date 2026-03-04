#!/usr/bin/env bash

# Shared environment helpers for operator scripts.

lf_default_mamba_env() {
  echo "${LAYFLOW_MAMBA_ENV:-layflow-ml}"
}

lf_is_in_mamba_env() {
  local expected_env="${1:-}"
  if [[ -z "${expected_env}" ]]; then
    return 1
  fi

  if [[ "${CONDA_DEFAULT_ENV:-}" == "${expected_env}" ]]; then
    return 0
  fi
  if [[ "${MAMBA_DEFAULT_ENV:-}" == "${expected_env}" ]]; then
    return 0
  fi
  if [[ -n "${CONDA_PREFIX:-}" ]] && [[ "$(basename "${CONDA_PREFIX}")" == "${expected_env}" ]]; then
    return 0
  fi

  return 1
}

lf_have_mamba_env() {
  local expected_env="${1:-}"
  if [[ -z "${expected_env}" ]]; then
    return 1
  fi
  if ! command -v micromamba >/dev/null 2>&1; then
    return 1
  fi

  micromamba env list 2>/dev/null | awk '{print $1}' | grep -Fxq "${expected_env}"
}

lf_normalize_sandbox_mode() {
  printf '%s' "${1:-}" | tr '[:upper:]' '[:lower:]' | xargs
}

lf_is_host_sandbox_mode() {
  local sandbox_mode
  sandbox_mode="$(lf_normalize_sandbox_mode "${1:-}")"
  if [[ "${sandbox_mode}" == "host" || "${sandbox_mode}" == "local" || "${sandbox_mode}" == "no-docker" || "${sandbox_mode}" == "nodocker" ]]; then
    return 0
  fi
  return 1
}

lf_enable_host_sandbox_defaults() {
  local repo_root="${1:-}"
  local python_root=""
  if [[ -z "${repo_root}" ]]; then
    return 1
  fi

  # Prefer flattened repo layout (`<repo>/app`) and keep legacy fallback
  # for historical backend layout (`<repo>/backend/app`).
  if [[ -d "${repo_root}/app" ]]; then
    python_root="${repo_root}"
  elif [[ -d "${repo_root}/backend/app" ]]; then
    python_root="${repo_root}/backend"
  else
    python_root="${repo_root}"
  fi

  export LAYFLOW_BACKEND_DIR="${python_root}"
  if [[ -n "${PYTHONPATH:-}" ]]; then
    export PYTHONPATH="${python_root}:${PYTHONPATH}"
  else
    export PYTHONPATH="${python_root}"
  fi
  export LAYRA_CODE_SANDBOX="${LAYRA_CODE_SANDBOX:-host}"

  if lf_is_host_sandbox_mode "${LAYRA_CODE_SANDBOX}"; then
    export ALLOW_HOST_SANDBOX="${ALLOW_HOST_SANDBOX:-1}"
    export SANDBOX_SHARED_VOLUME="${SANDBOX_SHARED_VOLUME:-/tmp/layra_sandbox_workspace}"
  fi
}

lf_require_mamba_env_or_die() {
  local expected_env="${1:-}"
  local non_interactive_hint="${2:-}"
  local show_opt_out="${3:-true}"
  if [[ -z "${expected_env}" || -z "${non_interactive_hint}" ]]; then
    echo "ERROR: lf_require_mamba_env_or_die expects <env> and <invocation hint>." >&2
    exit 1
  fi

  if ! command -v micromamba >/dev/null 2>&1; then
    echo "ERROR: LAYFLOW_USE_MAMBA=true but micromamba is not available on PATH." >&2
    exit 1
  fi
  if ! lf_is_in_mamba_env "${expected_env}"; then
    echo "ERROR: Not running inside micromamba env '${expected_env}'." >&2
    echo "Start here (recommended):" >&2
    echo "  scripts/shell_ml.sh" >&2
    echo "Or run non-interactively:" >&2
    echo "  ${non_interactive_hint}" >&2
    if [[ "${show_opt_out}" == "true" ]]; then
      echo "Opt-out (debug only): set LAYFLOW_USE_MAMBA=auto or LAYFLOW_USE_MAMBA=false" >&2
    fi
    exit 1
  fi
}
