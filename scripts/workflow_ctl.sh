#!/usr/bin/env bash
set -euo pipefail

# workflow_ctl.sh
#
# Small helper for inspecting/canceling/resuming headless workflow tasks.
#
# Usage:
#   scripts/workflow_ctl.sh inspect <task_id>
#   scripts/workflow_ctl.sh cancel <task_id>
#   scripts/workflow_ctl.sh resume-debug <task_id> --workflow <path> [--breakpoints ...]
#   scripts/workflow_ctl.sh resume-input <task_id> --workflow <path> [--breakpoints ...]

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

canonical_workflow_path="backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json"
legacy_workflow_path="backend/app/workflows/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json"
default_workflow_path="${canonical_workflow_path}"
if [[ ! -f "${default_workflow_path}" && -f "${legacy_workflow_path}" ]]; then
  default_workflow_path="${legacy_workflow_path}"
fi

cmd="${1:-}"
if [[ -z "${cmd}" ]]; then
  echo "usage: scripts/workflow_ctl.sh <inspect|cancel|resume-debug|resume-input> ..." >&2
  exit 2
fi
shift

_redis_host_port() {
  local raw="$1"
  if [[ "${raw}" == redis://* ]]; then
    local rest="${raw#redis://}"
    rest="${rest%%/*}"
    rest="${rest##*@}"
    if [[ "${rest}" == *:* ]]; then
      echo "${rest%%:*} ${rest##*:}"
    else
      echo "${rest} 6379"
    fi
    return 0
  fi
  if [[ "${raw}" == *:* ]]; then
    echo "${raw%%:*} ${raw##*:}"
  else
    echo "${raw} 6379"
  fi
}

_redis_cli() {
  local host="$1"
  local port="$2"
  local db="$3"
  local password="${REDIS_PASSWORD:-}"
  shift 3
  if [[ -n "${password}" ]]; then
    redis-cli --no-auth-warning -a "${password}" -h "${host}" -p "${port}" -n "${db}" "$@"
  else
    redis-cli -h "${host}" -p "${port}" -n "${db}" "$@"
  fi
}

_redis_effective_raw() {
  if [[ -n "${REDIS_DSN:-}" ]]; then
    echo "${REDIS_DSN}"
  elif [[ -n "${REDIS_URL:-}" ]]; then
    echo "${REDIS_URL}"
  else
    echo "localhost:6379"
  fi
}

task_id="${1:-}"
if [[ "${cmd}" == "inspect" || "${cmd}" == "cancel" || "${cmd}" == "resume-debug" || "${cmd}" == "resume-input" ]]; then
  if [[ -z "${task_id}" ]]; then
    echo "ERROR: task_id required" >&2
    exit 2
  fi
  shift
fi

raw_redis="$(_redis_effective_raw)"
host_port="$(_redis_host_port "${raw_redis}")"
redis_host="$(awk '{print $1}' <<<"${host_port}")"
redis_port="$(awk '{print $2}' <<<"${host_port}")"
redis_db="${REDIS_TASK_DB:-1}"

case "${cmd}" in
  inspect)
    echo "redis=${redis_host}:${redis_port} db=${redis_db}"
    echo "task_id=${task_id}"
    echo
    echo "workflow status:" \
      "$(_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HGET "workflow:${task_id}" status || true)"
    echo "workflow error:" \
      "$(_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HGET "workflow:${task_id}" error || true)"
    echo "operator status:" \
      "$(_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HGET "workflow:${task_id}:operator" status || true)"
    echo "has saved state:" \
      "$(_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" EXISTS "workflow:${task_id}:state" || true)"
    echo
    echo "events:" \
      "$(_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" XLEN "workflow:events:${task_id}" || true)"
    _redis_cli "${redis_host}" "${redis_port}" "${redis_db}" XREVRANGE "workflow:events:${task_id}" + - COUNT 5 || true
    ;;

  cancel)
    _redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HSET "workflow:${task_id}:operator" status canceling >/dev/null
    echo "ok: canceling set for task_id=${task_id}"
    ;;

  resume-debug)
    if [[ "$*" != *"--workflow"* ]]; then
      scripts/headless.sh resume-debug \
        --workflow "${default_workflow_path}" \
        --task-id "${task_id}" \
        "$@"
    else
      scripts/headless.sh resume-debug --task-id "${task_id}" "$@"
    fi
    ;;

  resume-input)
    if [[ "$*" != *"--workflow"* ]]; then
      scripts/headless.sh resume-input \
        --workflow "${default_workflow_path}" \
        --task-id "${task_id}" \
        "$@"
    else
      scripts/headless.sh resume-input --task-id "${task_id}" "$@"
    fi
    ;;

  *)
    echo "unknown subcommand: ${cmd}" >&2
    echo "expected: inspect | cancel | resume-debug | resume-input" >&2
    exit 2
    ;;
esac
