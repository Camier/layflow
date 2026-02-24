#!/usr/bin/env bash
set -euo pipefail

# Repo docs drift guard (non-destructive).
# - Scans a curated set of active docs/scripts for known drift markers.
# - Default: report-only (exit 0).
# - --strict: non-zero exit when any drift marker is found.

strict=0
if [[ "${1:-}" == "--strict" ]]; then
  strict=1
elif [[ $# -gt 0 ]]; then
  echo "Usage: $0 [--strict]" >&2
  exit 2
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

if ! command -v rg >/dev/null 2>&1; then
  echo "ERROR: rg (ripgrep) is required." >&2
  exit 2
fi

targets=(
  .env.example
  docs/README.md
  docs/REPO_ORGANIZATION.md
  docs/TOOLING_DOCS_MAP.md
  docs/ENV_DIAG.md
  docs/HEADLESS_BUNDLE_NODOCKER.md
  artifacts/README.md
  artifacts/consolidated_archives/README.md
  artifacts/consolidated_archives/20260219/README.md
  artifacts/consolidated_archives/20260219/backend_workflows_legacy_json.manifest.txt
  artifacts/consolidated_archives/20260219/backend_workflows_pointer_tree.manifest.txt
  artifacts/consolidated_archives/20260219/backend_workflow_backup_files.manifest.txt
  artifacts/consolidated_archives/20260219/workflow_output_generated.manifest.txt
  artifacts/consolidated_archives/20260219/ingest_validation_runs_legacy.manifest.txt
  artifacts/consolidated_archives/20260219/smoke_ledgers_legacy.manifest.txt
  artifacts/consolidated_archives/20260219/workflow_template_snapshots_legacy_20260213.manifest.txt
  artifacts/workflow_template_archives/README.md
  artifacts/workflow_template_archives/20260219/README.md
  workflow_output/README.md
  dist/README.md
  scripts/README.md
  scripts/project_status.sh
  scripts/headless.sh
  scripts/workflow_ctl.sh
  scripts/shell_ml.sh
  scripts/release_smoke.sh
  scripts/smoke_headless_pause_v5.sh
  scripts/run_rag_proxy.sh
  scripts/run_model_server.sh
  scripts/run_litellm_proxy.sh
  scripts/inspect_milvus_collections.py
  scripts/build_headless_bundle.sh
  model_server/app.py
  backend/scripts/run_workflow_headless.py
  backend/scripts/inspect_data_sources.py
  backend/README.md
  backend/app/README.md
  backend/app/api/README.md
  backend/app/api/endpoints/README.md
  backend/app/core/README.md
  backend/app/db/README.md
  backend/app/models/README.md
  backend/app/schemas/README.md
  backend/app/framework/README.md
  backend/app/eval/README.md
  backend/app/engine/README.md
  backend/app/engine/components/README.md
  backend/app/engine/WORKFLOWS_VERSIONS.md
  backend/app/engine/VLM_RAG_WIRING.md
  backend/app/engine/templates/README.md
  backend/app/engine/thesis_blueprint_minutieux/README.md
  backend/app/engine/thesis_blueprint_v3/README.md
  backend/app/engine/utils/README.md
  backend/rag_proxy/README.md
  backend/scripts/README.md
  backend/tests/README.md
  backend/data/README.md
)

findings=0
existing_targets=()
missing_targets=()

for target in "${targets[@]}"; do
  if [[ -e "${target}" ]]; then
    existing_targets+=("${target}")
  else
    missing_targets+=("${target}")
  fi
done

check_fixed() {
  local rule_id="$1"
  local needle="$2"
  local why="$3"
  local out
  if [[ ${#existing_targets[@]} -eq 0 ]]; then
    echo "SKIP ${rule_id}: no existing targets to scan"
    return
  fi
  out="$(rg -n --no-heading --fixed-strings "${needle}" "${existing_targets[@]}" || true)"
  if [[ -n "${out}" ]]; then
    findings=$((findings + 1))
    echo "FAIL ${rule_id}: ${why}"
    echo "${out}" | sed 's/^/  /'
  else
    echo "OK   ${rule_id}"
  fi
}

check_regex() {
  local rule_id="$1"
  local regex="$2"
  local why="$3"
  local out
  if [[ ${#existing_targets[@]} -eq 0 ]]; then
    echo "SKIP ${rule_id}: no existing targets to scan"
    return
  fi
  out="$(rg -n --no-heading -e "${regex}" "${existing_targets[@]}" || true)"
  if [[ -n "${out}" ]]; then
    findings=$((findings + 1))
    echo "FAIL ${rule_id}: ${why}"
    echo "${out}" | sed 's/^/  /'
  else
    echo "OK   ${rule_id}"
  fi
}

if [[ ${#missing_targets[@]} -gt 0 ]]; then
  findings=$((findings + 1))
  echo "FAIL TARGET_001: missing configured docs_status target path(s)"
  printf '  %s\n' "${missing_targets[@]}"
else
  echo "OK   TARGET_001"
fi

echo "docs_status: scanning ${#existing_targets[@]} existing target(s) (${#targets[@]} configured)"
echo "mode: $([[ ${strict} -eq 1 ]] && echo strict || echo report-only)"

check_fixed "ENV_001" "LAYFLOW_MAMBA_ENV=ml" "legacy mamba env alias found; canonical is layflow-ml."
check_fixed "ENV_002" "micromamba run -n ml" "legacy env name in command; use -n layflow-ml."
check_regex "ENV_003" "kanna2.*mandatory" "legacy env policy found; canonical is layflow-ml."
check_fixed "SVC_001" "MODEL_SERVER_URL=http://localhost:8005" "localhost endpoint drift; use 127.0.0.1:8005."
check_regex "DOC_001" 'Legacy JSON exports are retained under `archive/`' "stale workflow legacy path text."
check_fixed "DOC_002" "export REDIS_URL=localhost:6379" "legacy Redis export command in active docs."
check_fixed "DOC_003" "python3 backend/scripts/run_workflow_headless.py" "headless runner command should be micromamba-scoped in docs."
check_fixed "DOC_004" "workflow_output/sceletium_plan_structure.json" "stale workflow structure path; canonical is under backend/app/engine/templates/."

echo "----"
if [[ ${findings} -eq 0 ]]; then
  echo "docs_status: PASS (no drift markers found)"
  exit 0
fi

echo "docs_status: WARN (${findings} drift marker(s) found)"
if [[ ${strict} -eq 1 ]]; then
  echo "docs_status: FAIL (strict mode)"
  exit 1
fi

exit 0
