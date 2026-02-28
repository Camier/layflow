#!/usr/bin/env bash
# shellcheck disable=SC2034

# Shared canonical workflow template paths for operator scripts.

LF_CANONICAL_WORKFLOW_PATH="app/workflow_assets/templates/workflow_THESIS_OUTLINE_ACADEMIC_GENERIC_v2_COHERENCE_HUMAN_SMART.json"

# Keep the fallback list ordered by preferred replacement priority.
LF_FALLBACK_WORKFLOW_PATHS=(
  "app/workflow_assets/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json"
  "app/workflow_assets/templates/workflow_THESIS_BLUEPRINT_PLUS_EVAL_AUTOREPAIR_MERGED_v1_SANITIZED.json"
)
