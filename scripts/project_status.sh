#!/usr/bin/env bash
set -euo pipefail

# project_status.sh
#
# One-command, best-effort status snapshot for layflow on this machine.
# - Non-destructive: no writes, no deletes, no Milvus drops.
# - Does not require sudo.
#
# Usage:
#   scripts/project_status.sh
#   scripts/project_status.sh --strict
#
# Notes:
# - This script intentionally avoids auto-installing Python deps. If a suitable Python
#   env is not available, it will skip deep checks and print next commands.

strict="false"
if [[ "${1:-}" == "--strict" ]]; then
  strict="true"
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

# shellcheck source=scripts/lib/env.sh
source "${repo_root}/scripts/lib/env.sh"
# shellcheck source=scripts/lib/workflows.sh
source "${repo_root}/scripts/lib/workflows.sh"

_fail() {
  echo "FAIL: $*" >&2
  if [[ "${strict}" == "true" ]]; then
    exit 1
  fi
}

_have() { command -v "$1" >/dev/null 2>&1; }

echo "== layflow status =="
if _have date; then
  echo "time: $(date -Is)"
fi
echo "repo_root: ${repo_root}"
echo

echo "== Key env vars =="
echo "MILVUS_URI=${MILVUS_URI:-<unset>}"
echo "MODEL_SERVER_URL=${MODEL_SERVER_URL:-<unset>}"
echo "MODEL_SERVER_HOST=${MODEL_SERVER_HOST:-<unset>}"
echo "MODEL_SERVER_PORT=${MODEL_SERVER_PORT:-<unset>}"
echo "DATALAB_ROOT=${DATALAB_ROOT:-<unset>}"
echo "LAYFLOW_USE_MAMBA=${LAYFLOW_USE_MAMBA:-<unset>}"
echo "LAYFLOW_MAMBA_ENV=${LAYFLOW_MAMBA_ENV:-<unset>}"
echo

echo "== Local Python / tooling =="
if _have python3; then
  echo "python3: $(python3 -V 2>&1 || true)"
else
  echo "python3: <missing>"
  _fail "python3 is missing on PATH"
fi
if _have micromamba; then
  echo "micromamba: $(micromamba --version 2>&1 | head -n 1)"
else
  echo "micromamba: <missing>"
fi
echo "mamba_env_effective: $(lf_default_mamba_env)"

# Repo policy enforcement: strict mode requires that the caller is already inside the
# configured micromamba env to avoid accidental dependency drift (system python / user-site).
#
# Acceptable ways to satisfy this:
# - Start with: scripts/shell_ml.sh
# - Or run: micromamba run -n layflow-ml ./scripts/project_status.sh --strict
if [[ "${strict}" == "true" ]]; then
  expected_env="$(lf_default_mamba_env)"
  if ! _have micromamba; then
    echo "ERROR: --strict requires micromamba to enforce the ML env policy." >&2
    exit 1
  fi
  if ! lf_is_in_mamba_env "${expected_env}"; then
    echo "ERROR: Not running inside micromamba env '${expected_env}'." >&2
    echo "Start here (recommended):" >&2
    echo "  scripts/shell_ml.sh" >&2
    echo "Or run non-interactively:" >&2
    echo "  micromamba run -n ${expected_env} ./scripts/project_status.sh --strict" >&2
    exit 1
  fi
else
  expected_env="$(lf_default_mamba_env)"
  if _have micromamba && ! lf_is_in_mamba_env "${expected_env}"; then
    echo "NOTE: You are not currently running inside micromamba env '${expected_env}'." >&2
    echo "      Repo policy is to start in the ML env first: scripts/shell_ml.sh" >&2
  fi
fi
echo

echo "== Corpus presence (datalab_extraction/) =="
default_datalab_root="${repo_root}/datalab_extraction"
datalab_root="${DATALAB_ROOT:-${default_datalab_root}}"
echo "datalab_root_effective: ${datalab_root}"
if [[ -d "${datalab_root}" ]]; then
  # Keep this bounded: counting dirs is cheap and gives a quick "is the corpus there?" signal.
  doc_dirs="$(find "${datalab_root}" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')"
  echo "doc_dirs: ${doc_dirs}"
else
  echo "doc_dirs: <missing dir>"
  _fail "datalab_root_effective does not exist: ${datalab_root}"
fi
echo

echo "== Model server reachability (/health/ready or /health) =="
model_server_url="${MODEL_SERVER_URL:-}"
if [[ -z "${model_server_url}" ]]; then
  if [[ -n "${MODEL_SERVER_HOST:-}" && -n "${MODEL_SERVER_PORT:-}" ]]; then
    model_server_url="http://${MODEL_SERVER_HOST}:${MODEL_SERVER_PORT}"
  fi
fi
if [[ -z "${model_server_url}" ]]; then
  # Fall back to backend Settings default when env vars are not exported.
  # This avoids false "<unset>" reports when the app is still configured.
  model_server_url="$(
    PYTHONPATH="${repo_root}" python3 - <<'PY' 2>/dev/null || true
from app.core.config import settings
print((getattr(settings, "model_server_url", "") or "").strip())
PY
  )"
fi
model_server_url="$(printf '%s' "${model_server_url}" | tr -d '\r\n')"
model_server_url_fallback=""
if [[ "${model_server_url}" == http://model-server* ]]; then
  model_server_port="8005"
  if [[ "${model_server_url}" == http://model-server:* ]]; then
    model_server_port="${model_server_url##*:}"
  fi
  model_server_url_fallback="http://127.0.0.1:${model_server_port}"
fi

if [[ -n "${model_server_url}" ]]; then
  echo "model_server_url_effective: ${model_server_url}"
  if [[ -n "${model_server_url_fallback}" ]]; then
    echo "model_server_url_fallback: ${model_server_url_fallback}"
  fi
  py_probe_exec="python3"
  # If we're in the ML env, prefer that python for probes (avoids user-site drift).
  if _have python; then
    py_probe_exec="python"
  fi
  if _have "${py_probe_exec}"; then
    MODEL_SERVER_URL_EFFECTIVE="${model_server_url}" MODEL_SERVER_URL_FALLBACK="${model_server_url_fallback}" "${py_probe_exec}" - <<'PY' || exit_code=$?
import json
import os
import sys
from urllib.parse import urlparse
import urllib.request

base = (os.environ.get("MODEL_SERVER_URL_EFFECTIVE") or "").rstrip("/")
if not base:
    base = (os.environ.get("MODEL_SERVER_URL") or "").rstrip("/")
if not base:
    host = os.environ.get("MODEL_SERVER_HOST")
    port = os.environ.get("MODEL_SERVER_PORT")
    if host and port:
        base = f"http://{host}:{port}"

if not base:
    print("MODEL_SERVER: <unset>")
    raise SystemExit(0)

fallback = (os.environ.get("MODEL_SERVER_URL_FALLBACK") or "").rstrip("/")
candidates = [base]
if fallback and fallback not in candidates:
    candidates.append(fallback)

for candidate in candidates:
    for path in ("/health/ready", "/health"):
        url = candidate.rstrip("/") + path
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                body = r.read().decode("utf-8", errors="replace")
                print("GET", url, "->", r.status)
                try:
                    data = json.loads(body)
                    print("body:", json.dumps(data, sort_keys=True))
                except Exception:
                    print("body(raw):", body[:200])
                raise SystemExit(0)
        except Exception as e:
            print("GET", url, "-> ERROR", type(e).__name__, str(e))

raise SystemExit(1)
PY
    if [[ "${exit_code:-0}" != "0" ]]; then
      _fail "model server not reachable at ${model_server_url} (expected GET /health/ready or /health)"
    fi
  else
    echo "python missing; cannot probe model server URL"
    _fail "cannot probe model server"
  fi
else
  echo "MODEL_SERVER_URL not set and app settings default not available; skipping probe"
  _fail "MODEL_SERVER_URL is unresolved (needed for embeddings)"
fi
echo

echo "== Milvus inspection (read-only; requires pymilvus) =="
milvus_uri="${MILVUS_URI:-http://127.0.0.1:19530}"
echo "milvus_uri_effective: ${milvus_uri}"

py_exec=""
# Repo policy: prefer the dedicated micromamba env (`layflow-ml`) for any real checks.
if _have micromamba && _have rg; then
  mamba_env="$(lf_default_mamba_env)"
  if lf_have_mamba_env "${mamba_env}"; then
    py_exec="env PYTHONNOUSERSITE=1 micromamba run -n ${mamba_env} python"
  fi
elif [[ -x "${repo_root}/.venv/bin/python" ]]; then
  # Debug-only fallback; prefer `layflow-ml`.
  py_exec="${repo_root}/.venv/bin/python"
fi

if [[ -n "${py_exec}" ]]; then
  set +e
  # shellcheck disable=SC2086
  ${py_exec} scripts/inspect_milvus_collections.py --uri "${milvus_uri}" --format pretty
  rc=$?
  set -e
  if [[ "${rc}" != "0" ]]; then
    _fail "Milvus inspection failed (pymilvus missing or Milvus unreachable). Try: scripts/headless.sh inspect --no-neo4j"
  fi
else
  echo "No suitable Python env detected for pymilvus checks."
  echo "Next commands (preferred; requires micromamba env '$(lf_default_mamba_env)'):"
  echo "  PYTHONNOUSERSITE=1 micromamba run -n $(lf_default_mamba_env) python scripts/inspect_milvus_collections.py --uri ${milvus_uri}"
  echo "  scripts/headless.sh inspect --no-neo4j"
  if [[ "${strict}" == "true" ]]; then
    exit 1
  fi
fi
echo

echo "== Source hygiene guardrails (canonical paths) =="
source_hygiene_paths=(
  "${repo_root}/app"
  "${repo_root}/docs"
  "${repo_root}/scripts"
  "${repo_root}/model_server"
)
if [[ -d "${repo_root}/backend/app" ]]; then
  source_hygiene_paths+=("${repo_root}/backend/app")
fi
suspicious_files="$(
  find \
    "${source_hygiene_paths[@]}" \
    -type f \
    \( \
      -name '*.bak' -o \
      -name '*.bak[0-9]*' -o \
      -name '*.tmp' -o \
      -name '*.orig' -o \
      -name '*.corrupted' -o \
      -name '*~' \
    \) \
    2>/dev/null | sed "s#^${repo_root}/##" | sort || true
)"
if [[ -n "${suspicious_files}" ]]; then
  echo "suspicious_files:"
  printf '  %s\n' "${suspicious_files}"
  _fail "suspicious backup/temp files detected in canonical source paths"
else
  echo "suspicious_files: none"
fi
echo

echo "== Recommended next checks =="
mamba_env="$(lf_default_mamba_env)"
echo "1) Validate templates (offline):"
echo "   scripts/headless.sh validate --workflow ${LF_CANONICAL_WORKFLOW_PATH}"
echo "2) DataLab -> Milvus ingest/validate:"
echo "   NOTE: ingest pipeline helper is not included in this workspace; run your external ingestion runner."
echo

echo "== Done =="
