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

# shellcheck source=scripts/lib/env.sh
source "${ROOT_DIR}/scripts/lib/env.sh"
# shellcheck source=scripts/lib/workflows.sh
source "${ROOT_DIR}/scripts/lib/workflows.sh"

# Prefer host execution for code nodes (no Docker) in smoke runs.
lf_enable_host_sandbox_defaults "${ROOT_DIR}"

DEFAULT_WORKFLOW_JSON="${LF_CANONICAL_WORKFLOW_PATH}"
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
MAMBA_ENV="$(lf_default_mamba_env)"

RUNNER=(scripts/headless.sh run)

if [[ "$USE_MAMBA" == "true" ]]; then
  lf_require_mamba_env_or_die "${MAMBA_ENV}" "micromamba run -n ${MAMBA_ENV} scripts/smoke_headless_pause_v5.sh"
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
