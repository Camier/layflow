#!/bin/bash
# run_rag_proxy.sh - Start the RAG proxy service using micromamba layflow-ml environment
#
# Usage:
#   ./scripts/run_rag_proxy.sh                    # Run with defaults
#   RAG_PROXY_PORT=9000 ./scripts/run_rag_proxy.sh  # Custom port
#
# Environment Variables:
#   RAG_PROXY_PORT      - Port to listen on (default: 8088)
#   RAG_PROXY_HOST      - Host to bind to (default: 127.0.0.1)
#   MILVUS_URI          - Milvus connection URI (default: http://127.0.0.1:19530)
#   MODEL_SERVER_URL    - Model server URL (default: http://127.0.0.1:8005)
#   LOG_LEVEL           - Logging level (default: INFO)
#
# The service exposes:
#   GET  /health - Health check endpoint
#   POST /rag    - RAG search endpoint (main workflow endpoint)
#   GET  /       - Service info

set -e

# Configuration
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
RAG_PROXY_DIR="${PROJECT_ROOT}/services/rag_proxy"
if [[ ! -d "${RAG_PROXY_DIR}" ]]; then
    # Backward-compatible fallback for legacy layout.
    RAG_PROXY_DIR="${PROJECT_ROOT}/backend/rag_proxy"
fi
if [[ ! -d "${RAG_PROXY_DIR}" ]]; then
    echo "ERROR: Could not find rag_proxy directory (checked services/ and backend/)." >&2
    exit 1
fi

# shellcheck source=scripts/lib/env.sh
source "${PROJECT_ROOT}/scripts/lib/env.sh"

# Default values
RAG_PROXY_PORT="${RAG_PROXY_PORT:-8088}"
RAG_PROXY_HOST="${RAG_PROXY_HOST:-127.0.0.1}"
LOG_LEVEL="${LOG_LEVEL:-INFO}"
mamba_env="$(lf_default_mamba_env)"

# Required defaults for external-stores mode
export MILVUS_URI="${MILVUS_URI:-http://127.0.0.1:19530}"
export MODEL_SERVER_URL="${MODEL_SERVER_URL:-http://127.0.0.1:8005}"
export RAG_VECTOR_SEARCH_PROVIDER="${RAG_VECTOR_SEARCH_PROVIDER:-milvus_colpali_patch_maxsim}"
export RAG_EVIDENCE_BLOCKS_PROVIDER="${RAG_EVIDENCE_BLOCKS_PROVIDER:-milvus_embeddinglist}"
export RAG_EVIDENCE_BLOCKS_COLLECTION="${RAG_EVIDENCE_BLOCKS_COLLECTION:-colpali_kanna_128_evidence_blocks_el}"
export EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION="${EXTERNAL_MILVUS_COLPALI_PATCH_COLLECTION:-colpali_kanna_128}"
export RAG_EVIDENCE_BLOCKS_DATALAB_ROOT="${RAG_EVIDENCE_BLOCKS_DATALAB_ROOT:-${PROJECT_ROOT}/datalab_extraction}"

echo "=========================================="
echo "RAG Proxy Service"
echo "=========================================="
echo "Host: ${RAG_PROXY_HOST}"
echo "Port: ${RAG_PROXY_PORT}"
echo "Milvus URI: ${MILVUS_URI}"
echo "Model Server: ${MODEL_SERVER_URL}"
echo "Evidence Collection: ${RAG_EVIDENCE_BLOCKS_COLLECTION}"
echo "Log Level: ${LOG_LEVEL}"
echo "=========================================="

# Check prerequisites
check_milvus() {
    echo -n "Checking Milvus connection... "
    if PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" python -c "
from pymilvus import connections, utility
try:
    connections.connect('check', uri='${MILVUS_URI}', timeout=5)
    utility.list_collections(using='check')
    connections.disconnect('check')
    exit(0)
except Exception as e:
    print(f'FAIL: {e}')
    exit(1)
" 2>/dev/null; then
        echo "OK"
    else
        echo "FAILED"
        echo "Warning: Milvus may not be available. Start with: sudo systemctl start milvus"
    fi
}

check_model_server() {
    echo -n "Checking model server... "
    if curl -s -o /dev/null -w "%{http_code}" "${MODEL_SERVER_URL}/health" 2>/dev/null | grep -q "200"; then
        echo "OK"
    elif curl -s -o /dev/null -w "%{http_code}" "${MODEL_SERVER_URL}/" 2>/dev/null | grep -q "200\|404"; then
        echo "OK (no health endpoint)"
    else
        echo "FAILED"
        echo "Warning: Model server may not be available. Start with: ./scripts/run_model_server.sh"
    fi
}

# Run health checks
check_milvus
check_model_server

echo ""
echo "Starting RAG Proxy service on http://${RAG_PROXY_HOST}:${RAG_PROXY_PORT}"
echo "Endpoints:"
echo "  GET  /health - Health check"
echo "  POST /rag    - RAG search (workflow endpoint)"
echo ""
echo "Press Ctrl+C to stop"
echo ""

# Change to the rag_proxy directory for imports
cd "${RAG_PROXY_DIR}"

# Run the service
PYTHONNOUSERSITE=1 micromamba run -n "${mamba_env}" python -m uvicorn app:app \
    --host "${RAG_PROXY_HOST}" \
    --port "${RAG_PROXY_PORT}" \
    --log-level "${LOG_LEVEL,,}" \
    --no-access-log
