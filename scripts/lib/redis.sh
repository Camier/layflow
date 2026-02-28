#!/usr/bin/env bash

# Shared Redis helpers for operator scripts.

lf_redis_effective_raw() {
  if [[ -n "${REDIS_DSN:-}" ]]; then
    echo "${REDIS_DSN}"
  elif [[ -n "${REDIS_URL:-}" ]]; then
    echo "${REDIS_URL}"
  else
    echo "localhost:6379"
  fi
}

lf_redis_host_port() {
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

lf_redis_cli() {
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

lf_redis_ping() {
  local host="$1"
  local port="$2"
  local db="${3:-${REDIS_TASK_DB:-1}}"

  if ! command -v redis-cli >/dev/null 2>&1; then
    return 1
  fi

  lf_redis_cli "${host}" "${port}" "${db}" ping >/dev/null 2>&1
}
