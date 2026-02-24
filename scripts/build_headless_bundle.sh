#!/usr/bin/env bash
set -euo pipefail

# Build a minimal no-kafka/no-docker headless bundle (Option 2: includes VLM path).
#
# Usage:
#   scripts/build_headless_bundle.sh [output_dir]
#
# Default output:
#   dist/layflow-headless

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out_dir="${1:-${repo_root}/dist/layflow-headless}"

out_parent="$(cd "$(dirname "${out_dir}")" && pwd)"
out_dir="${out_parent}/$(basename "${out_dir}")"

if [[ -z "${out_dir}" || "${out_dir}" == "/" || "${out_dir}" == "${repo_root}" || "${out_dir}" == "${repo_root}/dist" ]]; then
  echo "ERROR: unsafe output directory: ${out_dir}" >&2
  echo "Refusing to clean this path. Use a dedicated bundle directory." >&2
  exit 2
fi

mkdir -p "${repo_root}/dist"
mkdir -p "${out_dir}"
find "${out_dir}" -mindepth 1 -maxdepth 1 -exec rm -rf {} +

missing_required_paths=()

copy_path() {
  local rel="$1"
  local required="${2:-0}"
  if [[ ! -e "${repo_root}/${rel}" ]]; then
    if [[ "${required}" == "1" ]]; then
      echo "ERROR: missing required path: ${rel}" >&2
      missing_required_paths+=("${rel}")
    else
      echo "WARN: missing path, skipped: ${rel}" >&2
    fi
    return 0
  fi

  rsync -a \
    --relative \
    --exclude '__pycache__/' \
    --exclude '*.pyc' \
    --exclude '*.bak*' \
    --exclude '*.orig' \
    --exclude '*.rej' \
    --exclude '*~' \
    --exclude '.DS_Store' \
    "${repo_root}/./${rel}" "${out_dir}/"
}

write_bundle_agents() {
  cat > "${out_dir}/AGENTS.md" <<'EOF'
# Generated Bundle Scope

This `dist/layflow-headless/` tree is generated output.

Rules:
- Do not treat files here as source-of-truth.
- Make source changes in canonical locations:
  - `backend/`
  - `scripts/`
  - `docs/`
- Rebuild this bundle via `scripts/build_headless_bundle.sh` after source changes.
EOF
}

# Runtime + dependency entrypoints (no docker)
copy_path "requirements.headless_nodocker.txt" 1
copy_path "backend/requirements.nodocker.txt" 1
copy_path "backend/README.md" 1

# Headless runners + operators
copy_path "scripts/headless.sh" 1
copy_path "scripts/smoke_headless_pause_v5.sh" 1
copy_path "scripts/workflow_ctl.sh" 1
copy_path "backend/scripts/__init__.py" 1
copy_path "backend/scripts/run_workflow_headless.py" 1
copy_path "backend/scripts/inspect_data_sources.py" 1

# Core app modules needed by headless workflow engine + VLM path
copy_path "backend/app/__init__.py" 1
copy_path "backend/app/README.md" 1
copy_path "backend/app/core" 1
copy_path "backend/app/db" 1
copy_path "backend/app/models" 1
copy_path "backend/app/utils"
copy_path "backend/app/rag"
copy_path "backend/app/engine" 1
copy_path "backend/scripts/README.md" 1

# Workflow assets SSOT (templates + blueprint assets + shared utils)
copy_path "backend/app/engine/WORKFLOWS_VERSIONS.md" 1
copy_path "backend/app/engine/VLM_RAG_WIRING.md" 1
copy_path "backend/app/engine/templates" 1
copy_path "backend/app/engine/thesis_blueprint_minutieux" 1
copy_path "backend/app/engine/thesis_blueprint_v3" 1
copy_path "backend/app/engine/utils" 1

# Bundle README
copy_path "docs/HEADLESS_BUNDLE_NODOCKER.md" 1

if [[ ${#missing_required_paths[@]} -gt 0 ]]; then
  echo
  echo "ERROR: bundle build aborted due to missing required path(s):" >&2
  printf '  %s\n' "${missing_required_paths[@]}" >&2
  exit 1
fi

cp "${out_dir}/docs/HEADLESS_BUNDLE_NODOCKER.md" "${out_dir}/README.md"
write_bundle_agents

echo "Built bundle at: ${out_dir}"
echo "Open: ${out_dir}/README.md"
