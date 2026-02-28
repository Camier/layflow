#!/usr/bin/env bash
set -euo pipefail

# release_smoke.sh
#
# One-command release preflight for this workspace.
# - Non-destructive: validates docs drift, workflow template validation, tests, and import/config gates.
# - Optional runtime startup probe can be enabled with --with-runtime.
#
# Usage:
#   scripts/release_smoke.sh
#   scripts/release_smoke.sh --workflow app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json
#   scripts/release_smoke.sh --eval-dataset-id <dataset_id>
#   scripts/release_smoke.sh --with-runtime

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

# shellcheck source=scripts/lib/env.sh
source "${repo_root}/scripts/lib/env.sh"
# shellcheck source=scripts/lib/workflows.sh
source "${repo_root}/scripts/lib/workflows.sh"

mamba_env="$(lf_default_mamba_env)"
workflow_path="${LF_CANONICAL_WORKFLOW_PATH}"
fallback_workflow_paths=("${LF_FALLBACK_WORKFLOW_PATHS[@]}")
workflow_explicit="false"
with_runtime="false"
eval_dataset_id="${EVAL_DATASET_ID:-}"

python_root="${repo_root}"
if [[ -d "${repo_root}/backend/app" ]]; then
  python_root="${repo_root}/backend"
fi

_normalize_workflow_path() {
  local path="${1:-}"
  if [[ ! -d "${repo_root}/backend" && "${path}" == backend/* ]]; then
    path="${path#backend/}"
  fi
  printf '%s\n' "${path}"
}

workflow_path="$(_normalize_workflow_path "${workflow_path}")"
for idx in "${!fallback_workflow_paths[@]}"; do
  fallback_workflow_paths[$idx]="$(_normalize_workflow_path "${fallback_workflow_paths[$idx]}")"
done

usage() {
  cat <<EOF
Usage: scripts/release_smoke.sh [options]

Options:
  --workflow <path>        Workflow template to validate (default: ${workflow_path})
  --eval-dataset-id <id>   Run eval gate against a real dataset id (optional)
  --with-runtime           Probe uvicorn startup (requires live backing services)
  -h, --help               Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "${1}" in
    --workflow)
      if [[ $# -lt 2 || "${2:-}" == -* ]]; then
        echo "ERROR: --workflow requires a path value." >&2
        usage >&2
        exit 2
      fi
      workflow_path="${2:-}"
      workflow_explicit="true"
      shift 2
      ;;
    --eval-dataset-id)
      if [[ $# -lt 2 || "${2:-}" == -* ]]; then
        echo "ERROR: --eval-dataset-id requires a dataset id value." >&2
        usage >&2
        exit 2
      fi
      eval_dataset_id="${2:-}"
      shift 2
      ;;
    --with-runtime)
      with_runtime="true"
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

  echo "ERROR: micromamba env '${mamba_env}' is required for release smoke checks." >&2
  echo "Fix: scripts/shell_ml.sh  (or)  micromamba run -n ${mamba_env} scripts/release_smoke.sh" >&2
  exit 1
}

_step() {
  echo
  echo "== $* =="
}

_auto_select_valid_workflow() {
  local initial_path="$1"
  local candidate=""
  local candidates=("${initial_path}" "${fallback_workflow_paths[@]}")

  for candidate in "${candidates[@]}"; do
    if [[ ! -f "${candidate}" ]]; then
      continue
    fi
    if _run_in_env scripts/headless.sh validate --workflow "${candidate}" >/dev/null 2>&1; then
      echo "${candidate}"
      return 0
    fi
  done

  return 1
}

if [[ ! -f ".env" ]]; then
  echo "ERROR: missing repo-root .env file." >&2
  echo "Create it from template: cp .env.example .env" >&2
  exit 1
fi

workflow_path="$(_normalize_workflow_path "${workflow_path}")"

if [[ "${workflow_explicit}" == "true" && ! -f "${workflow_path}" ]]; then
  echo "ERROR: workflow file not found: ${workflow_path}" >&2
  exit 1
fi

_step "Env template guard"
if rg -n '^(MONGODB_ROOT_USERNAME|MONGODB_ROOT_PASSWORD)\s*=\s*$' .env >/dev/null; then
  echo "ERROR: one or more required values are empty in .env (MONGODB_ROOT_USERNAME/MONGODB_ROOT_PASSWORD)." >&2
  exit 1
fi
if rg -n '^(MONGODB_ROOT_USERNAME|MONGODB_ROOT_PASSWORD)\s*=.*CHANGE_ME' .env >/dev/null; then
  echo "ERROR: .env still contains CHANGE_ME placeholders for required values." >&2
  exit 1
fi

_step "Docs drift gate"
./scripts/docs_status.sh --strict

if [[ "${workflow_explicit}" != "true" ]]; then
  selected_workflow="$(_auto_select_valid_workflow "${workflow_path}" || true)"
  if [[ -z "${selected_workflow}" ]]; then
    echo "ERROR: no valid workflow template found for release smoke gate." >&2
    exit 1
  fi
  if [[ "${selected_workflow}" != "${workflow_path}" ]]; then
    echo "WARN: default workflow failed validate-only: ${workflow_path}"
    echo "WARN: auto-switching release smoke workflow to: ${selected_workflow}"
  fi
  workflow_path="${selected_workflow}"
fi

_step "Workflow validate-only gate"
_run_in_env scripts/headless.sh validate --workflow "${workflow_path}"

_step "Pytest gate"
_run_in_env bash -lc "cd '${python_root}' && PYTHONPATH=. python -m pytest -q"

_step "API config/import gate"
_run_in_env bash -lc "cd '${python_root}' && PYTHONPATH=. python -c \"from app.core.config import settings, validate_settings; validate_settings(); assert (settings.allowed_origins or '').strip(), 'ALLOWED_ORIGINS is empty'; import app.api.endpoints.chat as _chat; import app.main as _main; print('api_config_import_ok')\""

_step "Eval gate CLI health"
_run_in_env python scripts/eval_gate.py --help >/dev/null
echo "eval_gate_cli_ok"

if [[ -n "${eval_dataset_id}" ]]; then
  _step "Eval threshold gate"
  _run_in_env python scripts/eval_gate.py --dataset-id "${eval_dataset_id}" --stage production
else
  echo
  echo "SKIP eval threshold gate: provide --eval-dataset-id <id> (or EVAL_DATASET_ID) for a live pass/fail run."
fi

if [[ "${with_runtime}" == "true" ]]; then
  _step "Runtime startup probe (requires live dependencies)"
  set +e
  _run_in_env bash -lc "cd '${python_root}' && PYTHONPATH=. timeout 12s uvicorn app.main:app --host 127.0.0.1 --port 8090"
  runtime_rc=$?
  set -e
  if [[ "${runtime_rc}" != "0" && "${runtime_rc}" != "124" ]]; then
    echo "ERROR: runtime startup probe failed with exit code ${runtime_rc}" >&2
    exit "${runtime_rc}"
  fi
  if [[ "${runtime_rc}" == "124" ]]; then
    echo "runtime_probe_ok (startup reached timeout window)"
  else
    echo "runtime_probe_ok"
  fi
fi

echo
echo "release_smoke: PASS"
