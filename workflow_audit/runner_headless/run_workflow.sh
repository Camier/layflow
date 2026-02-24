#!/bin/bash
# Minimal headless workflow runner wrapper
#
# This script runs the workflow using HostCodeSandbox (no Docker required).
# It sets the necessary environment variables before running.
#
# Usage:
#   ./run_workflow.sh path/to/workflow.json [--validate-only]
#
# Requirements:
#   - PYTHONPATH=backend
#   - Redis running (for checkpoints)
#   - HostCodeSandbox enabled via ALLOW_HOST_SANDBOX=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(dirname "$SCRIPT_DIR")/../../backend"

# Enable host sandbox (no Docker)
export LAYRA_CODE_SANDBOX=host
export ALLOW_HOST_SANDBOX=1

# Run via existing headless runner
cd "$BACKEND_DIR"
exec python scripts/run_workflow_headless.py "$@"
