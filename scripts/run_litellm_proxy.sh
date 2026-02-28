#!/bin/bash
# run_litellm_proxy.sh - DISABLED by default.
#
# Policy for this workspace: use the pre-configured external LiteLLM instance.
# Do not start a local instance unless explicitly forced.
#
# This repo's workflow templates often point at an OpenAI-compatible proxy:
#   http://127.0.0.1:4000/v1
#
# Usage:
#   ./scripts/run_litellm_proxy.sh
#   LITELLM_PORT=4001 ./scripts/run_litellm_proxy.sh
#   LITELLM_CONFIG=/abs/path/to/litellm_config.yaml ./scripts/run_litellm_proxy.sh
#
# Environment Variables:
#   LITELLM_HOST            - Bind host (default: 127.0.0.1)
#   LITELLM_PORT            - Bind port (default: 4000)
#   LITELLM_CONFIG          - Path to LiteLLM YAML config (required)
#   LITELLM_MASTER_KEY      - Optional auth key for the proxy (recommended if exposed beyond localhost)
#
# Upstream provider env vars referenced by our config (examples; do not commit secrets):
#   DEEPSEEK_API_BASE, DEEPSEEK_API_KEY
#   ZAI_API_BASE, ZAI_API_KEY
#   OPENAI_API_BASE, OPENAI_API_KEY
#   GPT_OSS_API_BASE, GPT_OSS_API_KEY
#   OLLAMA_CLOUD_API_BASE, OLLAMA_CLOUD_API_KEY
#
# Notes:
# - This script intentionally does NOT manage Postgres/Redis. If your LiteLLM config
#   requires virtual keys (/key/*), set DATABASE_URL and start a DB yourself.
# - If LiteLLM is not installed in `layflow-ml`, the script prints an install command and exits.

set -euo pipefail

if [[ "${ALLOW_LOCAL_LITELLM:-0}" != "1" ]]; then
  echo "Local LiteLLM launch is disabled by policy." >&2
  echo "Use the existing configured instance (set LITELLM_PROXY_URL / OPENAI_API_BASE)." >&2
  echo "If you truly need local startup for debugging only, run with ALLOW_LOCAL_LITELLM=1." >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# shellcheck source=scripts/lib/env.sh
source "${PROJECT_ROOT}/scripts/lib/env.sh"

LITELLM_HOST="${LITELLM_HOST:-127.0.0.1}"
LITELLM_PORT="${LITELLM_PORT:-4000}"
mamba_env="$(lf_default_mamba_env)"
LITELLM_CONFIG="${LITELLM_CONFIG:-}"

if [[ -z "${LITELLM_CONFIG}" ]]; then
  echo "ERROR: LITELLM_CONFIG is required for local LiteLLM startup." >&2
  echo "Set LITELLM_CONFIG to an existing YAML config file." >&2
  echo "Example: LITELLM_CONFIG=/abs/path/to/litellm_config.yaml scripts/run_litellm_proxy.sh" >&2
  exit 1
fi

if [[ ! -f "${LITELLM_CONFIG}" ]]; then
  echo "ERROR: LiteLLM config not found: ${LITELLM_CONFIG}" >&2
  exit 1
fi

echo "=========================================="

echo "Tip: in another shell, wire workflow VLM nodes to this proxy with:"
echo "  export LAYFLOW_WIRE_LITELLM=1"
echo "  export LITELLM_PROXY_URL=http://${LITELLM_HOST}:${LITELLM_PORT}/v1"
if [[ -n "${LITELLM_MASTER_KEY:-}" ]]; then
  echo "  export LITELLM_API_KEY=<your-litellm-master-key>"
fi
echo ""
echo "LiteLLM Proxy (local, no Docker)"
echo "=========================================="
echo "Host:   ${LITELLM_HOST}"
echo "Port:   ${LITELLM_PORT}"
echo "Config: ${LITELLM_CONFIG}"
echo "URL:    http://${LITELLM_HOST}:${LITELLM_PORT}/v1"
echo "=========================================="

echo -n "Checking LiteLLM install in micromamba env '${mamba_env}'... "
if ! PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" python -c "import litellm" >/dev/null 2>&1; then
  echo "MISSING"
  echo ""
  echo "LiteLLM is not installed in '${mamba_env}'."
  echo "Install (will download packages):"
  echo "  PYTHONNOUSERSITE=1 micromamba run -n ${mamba_env} python -m pip install 'litellm[proxy]'"
  exit 1
fi
echo "OK"

echo ""
echo "Starting proxy..."
echo "Press Ctrl+C to stop"
echo ""

# LiteLLM typically exposes a `litellm` CLI entrypoint. Prefer it when available.
if PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" bash -lc "command -v litellm" >/dev/null 2>&1; then
  PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" litellm \
    --config "${LITELLM_CONFIG}" \
    --host "${LITELLM_HOST}" \
    --port "${LITELLM_PORT}"
else
  # Fallback if the entrypoint isn't on PATH for some reason.
  PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" python -m litellm \
    --config "${LITELLM_CONFIG}" \
    --host "${LITELLM_HOST}" \
    --port "${LITELLM_PORT}"
fi
