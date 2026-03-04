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

required_targets=(
  AGENTS.md
  OWNERSHIP.md
  .env.example
  docs/README.md
  docs/REPO_MAP.md
  docs/REPO_ORGANIZATION.md
  docs/TOOLING_DOCS_MAP.md
  docs/INFRASTRUCTURE.md
  docs/RAG_TESTING.md
  docs/WORKFLOWS.md
  docs/README_WORKFLOW_EXTRACTION_LAYRA.md
  docs/generated/README.md
  docs/generated/PERFORMANCE_LEVERS.md
  docs/generated/WORKFLOW_PROMPTS_COMPLETE.md
  docs/generated/WORKFLOW_PROMPTS_COMPLETE_AUTOREPAIR.md
  docs/ENV_DIAG.md
  docs/HEADLESS_BUNDLE_NODOCKER.md
  artifacts/README.md
  artifacts/consolidated_archives/README.md
  artifacts/consolidated_archives/20260219/README.md
  artifacts/workflow_template_archives/README.md
  artifacts/workflow_template_archives/20260219/README.md
  workflow_output/README.md
  dist/README.md
  reports/README.md
  scripts/README.md
  scripts/project_status.sh
  scripts/headless.sh
  scripts/workflow_ctl.sh
  scripts/lib/env.sh
  scripts/lib/workflows.sh
  scripts/shell_ml.sh
  scripts/release_smoke.sh
  scripts/smoke_headless_pause_v5.sh
  scripts/run_rag_proxy.sh
  scripts/run_model_server.sh
  scripts/run_litellm_proxy.sh
  scripts/render_workflow_ascii.py
  scripts/inspect_milvus_collections.py
  scripts/build_headless_bundle.sh
  model_server/app.py
  tools/run_workflow_headless.py
  tools/inspect_data_sources.py
  README.md
  ARCHITECTURE.md
  app/README.md
  app/AGENTS.md
  app/api/README.md
  app/api/endpoints/README.md
  app/core/README.md
  app/core/llm/README.md
  app/db/README.md
  app/models/README.md
  app/schemas/README.md
  app/framework/README.md
  app/eval/README.md
  app/eval/RESULTS.md
  app/eval/experiments.md
  app/retrieval/README.md
  app/engine/README.md
  app/engine/components/README.md
  app/engine/WORKFLOWS_VERSIONS.md
  app/engine/VLM_RAG_WIRING.md
  app/workflow_assets/AGENTS.md
  app/workflow_assets/templates/README.md
  app/engine/utils/README.md
  services/rag_proxy/README.md
  tools/AGENTS.md
  tools/README.md
  tests/README.md
  data/README.md
)

findings=0
existing_targets=()
missing_targets=()

for target in "${required_targets[@]}"; do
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

echo "docs_status: scanning ${#existing_targets[@]} existing target(s) (${#required_targets[@]} required)"
echo "mode: $([[ ${strict} -eq 1 ]] && echo strict || echo report-only)"

check_fixed "ENV_001" "LAYFLOW_MAMBA_ENV=ml" "legacy mamba env alias found; canonical is layflow-ml."
check_fixed "ENV_002" "micromamba run -n ml" "legacy env name in command; use -n layflow-ml."
check_regex "ENV_003" "kanna2.*mandatory" "legacy env policy found; canonical is layflow-ml."
check_fixed "SVC_001" "MODEL_SERVER_URL=http://localhost:8005" "localhost endpoint drift; use 127.0.0.1:8005."
check_regex "DOC_001" 'Legacy JSON exports are retained under `archive/`' "stale workflow legacy path text."
check_fixed "DOC_002" "export REDIS_URL=localhost:6379" "legacy Redis export command in active docs."
check_fixed "DOC_003" "python3 backend/tools/run_workflow_headless.py" "legacy backend-prefixed headless command in docs; use scripts/headless.sh or tools/run_workflow_headless.py."
check_fixed "DOC_004" "workflow_output/sceletium_plan_structure.json" "stale workflow structure path; canonical is under app/workflow_assets/templates/."
check_fixed "DOC_005" "Auto-started by test" "RAG proxy smoke behavior drift; proxy check is optional/skip-capable."
check_fixed "DOC_006" "pytest with coverage" "release smoke wording drift; gate currently uses python -m pytest -q."
check_fixed "DOC_007" 'Canonical workflow templates (`app/workflow_assets/templates/*.json`): `3`' "ambiguous template-count wording; prefer runtime-gated wording tied to test gate."
check_regex "DOC_008" '\*\*Total:\s*[0-9]+\s+tests\s*-\s*All passing' "hardcoded total test count in docs drifts quickly."
check_regex "DOC_009" '\*\*Test status:\s*[0-9]+/[0-9]+\s+passing' "hardcoded pass-rate status in docs drifts quickly."
check_fixed "PATH_001" "backend/app/" "stale backend path reference; structure is now flattened to app/."
check_fixed "PATH_002" "backend/tools/" "stale backend/tools path; canonical path is tools/."
check_fixed "PATH_003" "backend/rag_proxy/" "stale rag_proxy path; canonical path is services/rag_proxy/."
check_fixed "PATH_004" "backend/tests/" "stale tests path; canonical path is tests/."
check_fixed "PATH_005" 'canonical paths (`backend/`, `scripts/`, `docs/`)' "stale canonical path list still references backend/."
check_fixed "PATH_006" 'Workflow/runtime source: `backend/`, `scripts/`, `docs/`' "stale runtime source path list still references backend/."
check_regex "SEC_001" 'Authorization:\s*Bearer\s+sk-[A-Za-z0-9._-]{20,}' "possible committed bearer token in active docs/scripts."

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
