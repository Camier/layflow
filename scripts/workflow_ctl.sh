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

# shellcheck source=scripts/lib/redis.sh
source "${repo_root}/scripts/lib/redis.sh"
# shellcheck source=scripts/lib/workflows.sh
source "${repo_root}/scripts/lib/workflows.sh"

default_workflow_path="${LF_CANONICAL_WORKFLOW_PATH}"

cmd="${1:-}"
if [[ -z "${cmd}" ]]; then
  echo "usage: scripts/workflow_ctl.sh <inspect|cancel|resume-debug|resume-input> ..." >&2
  exit 2
fi
shift

task_id="${1:-}"
if [[ "${cmd}" == "inspect" || "${cmd}" == "cancel" || "${cmd}" == "resume-debug" || "${cmd}" == "resume-input" ]]; then
  if [[ -z "${task_id}" ]]; then
    echo "ERROR: task_id required" >&2
    exit 2
  fi
  shift
fi

raw_redis="$(lf_redis_effective_raw)"
host_port="$(lf_redis_host_port "${raw_redis}")"
redis_host="$(awk '{print $1}' <<<"${host_port}")"
redis_port="$(awk '{print $2}' <<<"${host_port}")"
redis_db="${REDIS_TASK_DB:-1}"

case "${cmd}" in
  inspect)
    echo "redis=${redis_host}:${redis_port} db=${redis_db}"
    echo "task_id=${task_id}"
    echo
    echo "workflow status:" \
      "$(lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HGET "workflow:${task_id}" status || true)"
    echo "workflow error:" \
      "$(lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HGET "workflow:${task_id}" error || true)"
    echo "operator status:" \
      "$(lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HGET "workflow:${task_id}:operator" status || true)"
    echo "has saved state:" \
      "$(lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" EXISTS "workflow:${task_id}:state" || true)"
    echo
    echo "events:" \
      "$(lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" XLEN "workflow:events:${task_id}" || true)"
    lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" XREVRANGE "workflow:events:${task_id}" + - COUNT 5 || true
    ;;

  cancel)
    lf_redis_cli "${redis_host}" "${redis_port}" "${redis_db}" HSET "workflow:${task_id}:operator" status canceling >/dev/null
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
