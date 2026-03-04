#!/usr/bin/env bash
set -euo pipefail

# headless.sh
#
# One-command, reproducible headless runner wrapper for this repo.
# - Preferred: run inside an existing micromamba env (default: `layflow-ml`) if available
# - Fallback: creates/uses a local venv at `.venv/` and installs `requirements.headless.txt`
# - Runs the requested subcommand
#
# Usage:
#   scripts/headless.sh validate --workflow <path>
#   scripts/headless.sh run --workflow <path> --set thesis_topic="..." --set thesis_language=fr
#   scripts/headless.sh resume-debug --workflow <path> --task-id <task_id>
#   scripts/headless.sh resume-input --workflow <path> --task-id <task_id>
#   scripts/headless.sh inspect [--sample] [--json]
#
# Notes:
# - This will auto-start a local Redis if configured for localhost and not reachable.
# - It does NOT auto-start Milvus/Neo4j/Docker.
# - ZERO mocks: this script does not add any fake mode.

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

# shellcheck source=scripts/lib/env.sh
source "${repo_root}/scripts/lib/env.sh"
# shellcheck source=scripts/lib/redis.sh
source "${repo_root}/scripts/lib/redis.sh"

# Headless runtime defaults:
# - Prefer running code nodes WITHOUT Docker (HostCodeSandbox) unless explicitly overridden.
# - Ensure code node imports resolve from the current repo root; env helper
#   keeps legacy `backend/app` fallback when needed.
lf_enable_host_sandbox_defaults "${repo_root}"

_ensure_local_redis() {
  # Auto-start Redis only when connecting to localhost.
  local raw
  raw="$(lf_redis_effective_raw)"

  local host_port
  host_port="$(lf_redis_host_port "${raw}")"
  local host port
  host="$(awk '{print $1}' <<<"${host_port}")"
  port="$(awk '{print $2}' <<<"${host_port}")"
  local redis_db="${REDIS_TASK_DB:-1}"

  if lf_redis_ping "${host}" "${port}" "${redis_db}"; then
    return 0
  fi

  if [[ "${host}" != "127.0.0.1" && "${host}" != "localhost" ]]; then
    echo "ERROR: Redis is not reachable at ${host}:${port}." >&2
    echo "This script only auto-starts Redis for localhost. Set REDIS_DSN/REDIS_URL to a reachable instance." >&2
    exit 1
  fi

  if ! command -v redis-server >/dev/null 2>&1; then
    echo "ERROR: redis-server is not installed, and Redis is not reachable at ${host}:${port}." >&2
    exit 1
  fi

  local redis_dir="${LAYFLOW_REDIS_DIR:-/tmp/layflow-redis-${port}}"
  mkdir -p "${redis_dir}"

  local pidfile="${redis_dir}/redis.pid"
  local logfile="${redis_dir}/redis.log"

  local unit="layflow-redis-${port}"
  if command -v systemctl >/dev/null 2>&1; then
    if systemctl --user is-active --quiet "${unit}.service" 2>/dev/null; then
      return 0
    fi
  fi

  # Start a non-persistent local Redis for headless runs.
  # NOTE: We intentionally disable RDB/AOF to avoid writing artifacts.
  #
  # Important: when invoked via `micromamba run`, background processes can keep the
  # wrapper alive. Prefer launching Redis as a user systemd unit when available.
  if command -v systemd-run >/dev/null 2>&1 && command -v systemctl >/dev/null 2>&1; then
    systemd-run --user --quiet --collect \
      --unit "${unit}" \
      --property "Restart=no" \
      --property "KillMode=process" \
      redis-server \
        --bind 127.0.0.1 \
        --port "${port}" \
        --save "" \
        --appendonly no \
        --dir "${redis_dir}" \
        --pidfile "${pidfile}" \
        --logfile "${logfile}" \
        --daemonize no \
        </dev/null >/dev/null 2>&1 || true
  elif command -v setsid >/dev/null 2>&1; then
    setsid -f redis-server \
      --bind 127.0.0.1 \
      --port "${port}" \
      --save "" \
      --appendonly no \
      --dir "${redis_dir}" \
      --pidfile "${pidfile}" \
      --logfile "${logfile}" \
      --daemonize no \
      </dev/null >/dev/null 2>&1 || true
  else
    redis-server \
      --bind 127.0.0.1 \
      --port "${port}" \
      --save "" \
      --appendonly no \
      --dir "${redis_dir}" \
      --pidfile "${pidfile}" \
      --logfile "${logfile}" \
      --daemonize yes \
      </dev/null >/dev/null 2>&1 || true
  fi

  for _ in $(seq 1 50); do
    if lf_redis_ping "${host}" "${port}" "${redis_db}"; then
      return 0
    fi
    sleep 0.1
  done

  echo "ERROR: Failed to start local Redis at ${host}:${port}." >&2
  echo "Log: ${logfile}" >&2
  exit 1
}

maybe_mamba_env="$(lf_default_mamba_env)"
# Repo policy: default to the dedicated micromamba env (layflow-ml). Allow opt-out for debugging.
# - LAYFLOW_USE_MAMBA=true  (default): require micromamba env
# - LAYFLOW_USE_MAMBA=auto  : use micromamba if available; else venv fallback
# - LAYFLOW_USE_MAMBA=false : force venv fallback
use_mamba="${LAYFLOW_USE_MAMBA:-true}"

have_micromamba="false"
if command -v micromamba >/dev/null 2>&1; then
  have_micromamba="true"
fi

python_exec=""
pip_exec=""

if [[ "${use_mamba}" == "true" || ( "${use_mamba}" == "auto" && "${have_micromamba}" == "true" ) ]]; then
  if [[ "${use_mamba}" == "true" ]]; then
    # Repo policy: do not silently run under system python.
    lf_require_mamba_env_or_die "${maybe_mamba_env}" "micromamba run -n ${maybe_mamba_env} scripts/headless.sh <cmd> [args...]"
  fi

  # Verify the env exists and can import the minimal deps. If not, fall back to venv mode.
  if lf_have_mamba_env "${maybe_mamba_env}"; then
    if PYTHONNOUSERSITE=1 micromamba run -n "${maybe_mamba_env}" python - <<'PY' >/dev/null 2>&1
import pydantic, redis, pymilvus, neo4j, httpx  # noqa: F401
PY
    then
      # Avoid importing conflicting user-site packages (e.g., ~/.local transformers).
      # If we're already running inside the env, don't nest `micromamba run`.
      if lf_is_in_mamba_env "${maybe_mamba_env}"; then
        python_exec=(env PYTHONNOUSERSITE=1 python)
        pip_exec=(env PYTHONNOUSERSITE=1 python -m pip)
      else
        python_exec=(env PYTHONNOUSERSITE=1 micromamba run -n "${maybe_mamba_env}" python)
        pip_exec=(env PYTHONNOUSERSITE=1 micromamba run -n "${maybe_mamba_env}" python -m pip)
      fi
    fi
  fi
fi

if [[ ${#python_exec[@]} -eq 0 ]]; then
  if [[ "${use_mamba}" == "true" ]]; then
    echo "ERROR: micromamba env '${maybe_mamba_env}' is required but not usable." >&2
    echo "Fix:" >&2
    echo "- Ensure micromamba is installed and the env exists: micromamba env list" >&2
    echo "- Ensure '${maybe_mamba_env}' contains required deps (pydantic/redis/pymilvus/neo4j/httpx)" >&2
    echo "Opt-out (debug only): set LAYFLOW_USE_MAMBA=auto or LAYFLOW_USE_MAMBA=false" >&2
    exit 1
  fi

  # venv fallback (works on any machine that has Python).
  if [[ ! -d ".venv" ]]; then
    python -m venv .venv
  fi

  # shellcheck disable=SC1091
  source .venv/bin/activate

  python_exec=(python)
  pip_exec=(python -m pip)

  "${pip_exec[@]}" install -q --upgrade pip

  req_file="requirements.headless.txt"
  backend_sandbox="$(lf_normalize_sandbox_mode "${LAYRA_CODE_SANDBOX:-}")"
  if lf_is_host_sandbox_mode "${backend_sandbox}"; then
    req_file="requirements.headless_nodocker.txt"
  fi

  "${pip_exec[@]}" install -q -r "${req_file}"
fi

if [[ "${python_exec[0]}" == "micromamba" ]]; then
  # In micromamba mode we assume deps are managed by the env; do not mutate it implicitly.
  true
fi

cmd="${1:-}"
if [[ -z "${cmd}" ]]; then
  echo "usage: scripts/headless.sh <validate|run|resume-debug|resume-input|inspect> [args...]" >&2
  exit 2
fi
shift

case "${cmd}" in
  validate)
    "${python_exec[@]}" tools/run_workflow_headless.py "$@" --validate-only
    ;;
  run)
    _ensure_local_redis
    "${python_exec[@]}" tools/run_workflow_headless.py "$@"
    ;;
  resume-debug)
    _ensure_local_redis
    "${python_exec[@]}" tools/run_workflow_headless.py "$@" --resume-debug
    ;;
  resume-input)
    _ensure_local_redis
    "${python_exec[@]}" tools/run_workflow_headless.py "$@" --resume-input
    ;;
  inspect)
    "${python_exec[@]}" tools/inspect_data_sources.py "$@"
    ;;
  *)
    echo "unknown subcommand: ${cmd}" >&2
    echo "expected: validate | run | resume-debug | resume-input | inspect" >&2
    exit 2
    ;;
esac
