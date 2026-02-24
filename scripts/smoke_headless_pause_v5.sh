#!/usr/bin/env bash
set -euo pipefail

# Smoke: start the canonical thesis workflow headlessly and pause at the first VLM node.
#
# Purpose:
# - Confirms execution is "real" (redis writes happen) without requiring LLM API keys.
# - Produces a task_id you can later resume with --resume-debug/--resume-input.
#
# Requirements:
# - micromamba env (default: layflow-ml) OR a venv that can run the backend.
# - Redis reachable (defaults to REDIS_DSN=redis://127.0.0.1:6379). If not reachable and
#   configured for localhost, `scripts/headless.sh` will auto-start one.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

# Prefer host execution for code nodes (no Docker) in smoke runs.
export LAYFLOW_BACKEND_DIR="${ROOT_DIR}/backend"
export PYTHONPATH="${ROOT_DIR}/backend:${PYTHONPATH:-}"
export LAYRA_CODE_SANDBOX="${LAYRA_CODE_SANDBOX:-host}"
if [[ "${LAYRA_CODE_SANDBOX}" == "host" || "${LAYRA_CODE_SANDBOX}" == "local" || "${LAYRA_CODE_SANDBOX}" == "no-docker" || "${LAYRA_CODE_SANDBOX}" == "nodocker" ]]; then
  export ALLOW_HOST_SANDBOX="${ALLOW_HOST_SANDBOX:-1}"
  export SANDBOX_SHARED_VOLUME="${SANDBOX_SHARED_VOLUME:-/tmp/layra_sandbox_workspace}"
fi

DEFAULT_WORKFLOW_JSON="backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json"
if [[ ! -f "${DEFAULT_WORKFLOW_JSON}" && -f "backend/app/workflows/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json" ]]; then
  DEFAULT_WORKFLOW_JSON="backend/app/workflows/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json"
fi
WORKFLOW_JSON="${WORKFLOW_JSON:-${DEFAULT_WORKFLOW_JSON}}"
BREAKPOINTS="${BREAKPOINTS:-n1}" # n1 is the first VLM node in the v5 template.

# Global vars (safe defaults for a smoke)
THESIS_TOPIC="${THESIS_TOPIC:-SMOKE}"
THESIS_LANGUAGE="${THESIS_LANGUAGE:-fr}"

# LiteLLM wiring (enabled by default for headless testing).
export LAYFLOW_WIRE_LITELLM="${LAYFLOW_WIRE_LITELLM:-1}"
export LITELLM_PROXY_URL="${LITELLM_PROXY_URL:-${OPENAI_API_BASE:-}}"
export LITELLM_MODEL_MAP_JSON="${LITELLM_MODEL_MAP_JSON:-{\"deepseek-reasoner\":\"ollama-cloud/deepseek-v3.2\",\"deepseek-chat\":\"ollama-cloud/deepseek-v3.2\",\"glm-5\":\"zai-glm-5\",\"cliproxy-gpt-5.3-codex\":\"codex-gpt-5.3-codex\"}}"
if [[ -n "${LITELLM_MASTER_KEY:-}" && -z "${LITELLM_API_KEY:-}" ]]; then
  export LITELLM_API_KEY="${LITELLM_MASTER_KEY}"
fi
if [[ -n "${OPENAI_API_KEY:-}" && -z "${LITELLM_API_KEY:-}" ]]; then
  export LITELLM_API_KEY="${OPENAI_API_KEY}"
fi
if [[ "${LAYFLOW_WIRE_LITELLM}" == "1" || "${LAYFLOW_WIRE_LITELLM}" == "true" ]]; then
  if [[ -z "${LITELLM_PROXY_URL}" ]]; then
    echo "ERROR: LiteLLM wiring enabled but no proxy URL found." >&2
    echo "Set LITELLM_PROXY_URL (preferred) or OPENAI_API_BASE to your existing instance." >&2
    exit 2
  fi
fi

# Redis
# NOTE: these must be exported so the Python runner sees them.
export REDIS_DSN="${REDIS_DSN:-redis://127.0.0.1:6379}"
export REDIS_TASK_DB="${REDIS_TASK_DB:-1}"

# Runtime selection
USE_MAMBA="${LAYFLOW_USE_MAMBA:-true}"
MAMBA_ENV="${LAYFLOW_MAMBA_ENV:-layflow-ml}"

RUNNER=(scripts/headless.sh run)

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

if [[ "$USE_MAMBA" == "true" ]]; then
  if ! command -v micromamba >/dev/null 2>&1; then
    echo "ERROR: LAYFLOW_USE_MAMBA=true but micromamba is not available on PATH." >&2
    exit 1
  fi
  if ! _is_in_mamba_env "${MAMBA_ENV}"; then
    echo "ERROR: Not running inside micromamba env '${MAMBA_ENV}'." >&2
    echo "Start here (recommended):" >&2
    echo "  scripts/shell_ml.sh" >&2
    echo "Or run non-interactively:" >&2
    echo "  micromamba run -n ${MAMBA_ENV} scripts/smoke_headless_pause_v5.sh" >&2
    echo "Opt-out (debug only): set LAYFLOW_USE_MAMBA=auto or LAYFLOW_USE_MAMBA=false" >&2
    exit 1
  fi
fi

OUT="$(
  PYTHONNOUSERSITE=1 \
  LOG_STREAM=stderr \
  LOG_LEVEL=WARNING \
  "${RUNNER[@]}" \
    --workflow "$WORKFLOW_JSON" \
    --set thesis_topic="$THESIS_TOPIC" \
    --set thesis_language="$THESIS_LANGUAGE" \
    --breakpoints "$BREAKPOINTS"
)"

echo "$OUT"

TASK_ID="$(
  python -c 'import json,sys; print(json.loads(sys.stdin.read())["task_id"])' <<<"$OUT"
)"

echo
echo "task_id=$TASK_ID"
echo

echo "Resume (debug):" >&2
echo "  micromamba run -n ${MAMBA_ENV} env LAYFLOW_WIRE_LITELLM=${LAYFLOW_WIRE_LITELLM} LITELLM_PROXY_URL=${LITELLM_PROXY_URL} LITELLM_MODEL_MAP_JSON='${LITELLM_MODEL_MAP_JSON}' scripts/headless.sh resume-debug --workflow ${WORKFLOW_JSON} --task-id ${TASK_ID}" >&2
echo "Resume (input):" >&2
echo "  micromamba run -n ${MAMBA_ENV} env LAYFLOW_WIRE_LITELLM=${LAYFLOW_WIRE_LITELLM} LITELLM_PROXY_URL=${LITELLM_PROXY_URL} LITELLM_MODEL_MAP_JSON='${LITELLM_MODEL_MAP_JSON}' scripts/headless.sh resume-input --workflow ${WORKFLOW_JSON} --task-id ${TASK_ID}" >&2
echo

scripts/workflow_ctl.sh inspect "${TASK_ID}"
