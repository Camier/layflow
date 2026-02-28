#!/usr/bin/env bash
set -euo pipefail

# smoke_rag_e2e.sh
#
# One-command end-to-end RAG smoke:
# 1) Ensure model server is up
# 2) Ensure RAG proxy is up
# 3) Run scripts/test_rag_pipeline.py
# 4) Stop only services started by this script (unless --keep-services)

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

# shellcheck source=scripts/lib/env.sh
source "${repo_root}/scripts/lib/env.sh"

mamba_env="$(lf_default_mamba_env)"
keep_services="false"
query="traditional medicine ethnopharmacology plants"
top_k="12"

usage() {
  cat <<EOF
Usage: scripts/smoke_rag_e2e.sh [options]

Options:
  --query <text>       Query used by test_rag_pipeline.py
  --top-k <int>        Top-K used by test_rag_pipeline.py (default: 12)
  --keep-services      Do not stop services started by this script
  -h, --help           Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "${1}" in
    --query)
      query="${2:-}"
      shift 2
      ;;
    --top-k)
      top_k="${2:-}"
      shift 2
      ;;
    --keep-services)
      keep_services="true"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: unknown option: ${1}" >&2
      usage >&2
      exit 2
      ;;
  esac
done

_run_in_env() {
  if lf_is_in_mamba_env "${mamba_env}"; then
    PYTHONNOUSERSITE=1 "$@"
    return $?
  fi
  if lf_have_mamba_env "${mamba_env}"; then
    PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" "$@"
    return $?
  fi
  echo "ERROR: micromamba env '${mamba_env}' is required." >&2
  echo "Fix: scripts/shell_ml.sh" >&2
  exit 1
}

_start_bg_in_env() {
  local log_file="$1"
  shift

  if lf_is_in_mamba_env "${mamba_env}"; then
    env PYTHONNOUSERSITE=1 nohup "$@" > "${log_file}" 2>&1 &
    echo "$!"
    return 0
  fi
  if lf_have_mamba_env "${mamba_env}"; then
    env PYTHONNOUSERSITE=1 nohup micromamba run -n "${mamba_env}" "$@" > "${log_file}" 2>&1 &
    echo "$!"
    return 0
  fi

  echo "ERROR: micromamba env '${mamba_env}' is required." >&2
  echo "Fix: scripts/shell_ml.sh" >&2
  exit 1
}

_is_http_ok() {
  local url="$1"
  local code
  code="$(curl -sS -o /dev/null -w "%{http_code}" "${url}" || true)"
  [[ "${code}" == "200" ]]
}

_wait_for_http() {
  local label="$1"
  local url="$2"
  local timeout_seconds="$3"
  local started_at
  started_at="$(date +%s)"
  while true; do
    if _is_http_ok "${url}"; then
      echo "${label}: ready (${url})"
      return 0
    fi
    if (( "$(date +%s)" - started_at >= timeout_seconds )); then
      echo "ERROR: timeout waiting for ${label} at ${url}" >&2
      return 1
    fi
    sleep 1
  done
}

model_server_url="${MODEL_SERVER_URL:-http://127.0.0.1:8005}"
milvus_uri="${MILVUS_URI:-http://127.0.0.1:19530}"
rag_proxy_host="${RAG_PROXY_HOST:-127.0.0.1}"
rag_proxy_port="${RAG_PROXY_PORT:-8088}"
rag_proxy_url="http://${rag_proxy_host}:${rag_proxy_port}"
model_log="/tmp/layflow-model-server.log"
proxy_log="/tmp/layflow-rag-proxy.log"
model_pid=""
proxy_pid=""
started_model="false"
started_proxy="false"

cleanup() {
  if [[ "${keep_services}" == "true" ]]; then
    return 0
  fi

  if [[ "${started_proxy}" == "true" && -n "${proxy_pid}" ]] && kill -0 "${proxy_pid}" 2>/dev/null; then
    kill "${proxy_pid}" 2>/dev/null || true
  fi
  if [[ "${started_model}" == "true" && -n "${model_pid}" ]] && kill -0 "${model_pid}" 2>/dev/null; then
    kill "${model_pid}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "smoke_rag_e2e: checking model server (${model_server_url})"
if _is_http_ok "${model_server_url}/health"; then
  echo "model server: already running"
else
  echo "model server: starting (log: ${model_log})"
  model_pid="$(_start_bg_in_env "${model_log}" scripts/run_model_server.sh)"
  started_model="true"
  _wait_for_http "model server" "${model_server_url}/health" 180
fi

echo "smoke_rag_e2e: checking rag proxy (${rag_proxy_url})"
if _is_http_ok "${rag_proxy_url}/health"; then
  echo "rag proxy: already running"
else
  echo "rag proxy: starting (log: ${proxy_log})"
  proxy_pid="$(_start_bg_in_env "${proxy_log}" env MILVUS_URI="${milvus_uri}" MODEL_SERVER_URL="${model_server_url}" RAG_PROXY_HOST="${rag_proxy_host}" RAG_PROXY_PORT="${rag_proxy_port}" scripts/run_rag_proxy.sh)"
  started_proxy="true"
  _wait_for_http "rag proxy" "${rag_proxy_url}/health" 90
fi

echo "smoke_rag_e2e: running test_rag_pipeline.py"
_run_in_env bash -lc "cd '${repo_root}' && MILVUS_URI='${milvus_uri}' MODEL_SERVER_URL='${model_server_url}' RAG_PROXY_HOST='${rag_proxy_host}' RAG_PROXY_PORT='${rag_proxy_port}' PYTHONPATH=. python scripts/test_rag_pipeline.py --query \"${query}\" --top-k ${top_k}"

echo "smoke_rag_e2e: PASS"
