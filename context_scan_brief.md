# Context Scan Brief: Layflow Thesis Workspace

## Executive Summary
**Layflow** is a Python-based academic thesis generation system combining workflow orchestration with RAG (Retrieval-Augmented Generation). Built on FastAPI with MongoDB, Redis, and Milvus vector database, it orchestrates thesis generation through DAG-based workflows with Docker sandboxing for code execution. The system is **operational** with all services running locally, **100% test passing**, but has **credential validation needed** and **code quality issues**.

---

## 1. Repository Health Assessment

### ✅ **Tests: 100/100 PASS**
- **Command**: `cd backend && PYTHONPATH=. pytest`
- **Coverage**: 13% (1,485/11,768 statements)
- **Duration**: 8.53 seconds
- **Test policy**: Strict "no test doubles" enforcement (no mocks/fakes/dummies)

### ⚠️ **Type Checking: 196 ERRORS**
- Primary issues: `WorkflowGraph` subscripting, SSE awaitable mismatches
- **Files affected**: `workflow.py`, `sse.py`, `task_queue.py`

### ⚠️ **Linting: 153 Issues** (114 auto-fixable)
- Mostly unused imports (F401), import ordering (E402), unused variables (F841)
- **Fix command**: `ruff check app/ --fix`

### ⚠️ **Credential Validation Needed**
1. **`.env` file**: MongoDB password (`mongo577715`) + LiteLLM master key (`sk-HTl2EYE9neqdZcsjm2zt_Q`) - verify functionality
2. **Documentation**: Same API key exposed in `INFRASTRUCTURE.md` - replace with placeholder
3. **Debug script**: Hardcoded API key in `debug_wiring.py` - verify if still needed
4. **Deploy script**: Hardcoded fallback key in `deploy_v3.py` - verify if default is functional

---

## 2. System Architecture

### **Stack**
- **Primary**: Python 3.11 + FastAPI 0.129.0
- **Databases**: MongoDB (documents), Redis 6383 (caching/tasks), Milvus (vector)
- **Embeddings**: ColQwen2.5 vision-language model
- **Orchestration**: Custom DAG workflow engine with Docker sandboxing

### **Services Status**
| Service | Port | Status | Health Check |
|---------|------|--------|--------------|
| Main API | 8090 | Not running | N/A |
| Model Server | 8005 | **Running** | `curl http://127.0.0.1:8005/health` |
| RAG Proxy | 8088 | **Running** | `curl http://127.0.0.1:8088/health` |
| MongoDB | 27017 | **Running** | Verified via PyMongo |
| Redis | 6383 | **Running** | 2 keys present |
| Milvus | 19530 | **Running** | 9 collections active |

### **Milvus Collections (9)**
- `colpali_kanna_128`, `colpali_kanna_128_pages_sparse`, `colpali_kanna_128_el`
- `tez_entities`, `tez_chunks`, `colpali_kanna_128_evidence_blocks_el`
- `substance_embeddings`, `molecule_embeddings`, `tez_images`

---

## 3. Project Structure & Entrypoints

```
/LAB/@thesis/layflow/
├── backend/                    # Core FastAPI app
│   ├── app/main.py            # Primary API entrypoint (port 8090)
│   ├── app/engine/workflow_engine.py  # Workflow orchestrator (~943 LOC)
│   ├── app/core/llm/chat_service.py   # Unified RAG+LLM service (~1500 LOC)
│   ├── app/retrieval/evidence_ledger.py # Citation evidence (~1210 LOC)
│   └── tests/                 # 6 test files, 100 test cases
├── model_server/              # ColQwen2.5 embedding server (port 8005)
├── rag_proxy/                 # RAG proxy service (port 8088)
├── scripts/                   # 15+ operator scripts
├── docs/                      # Documentation
├── workflow_output/           # Run artifacts
├── datalab_extraction/        # Large corpora (data, not code)
└── model_weights/             # Local model checkpoints
```

### **Key Entrypoints**
1. **API**: `backend/app/main.py` (FastAPI app, CORS, lifespan)
2. **Model Server**: `model_server/app.py` (ColQwen2.5 embeddings)
3. **RAG Proxy**: `backend/rag_proxy/app.py` (standalone RAG service)
4. **Workflow Engine**: `backend/app/engine/workflow_engine.py`
5. **Canonical Workflow**: `backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json`

---

## 4. Development Commands

### **Service Management**
```bash
./scripts/run_model_server.sh      # Start embedding server
./scripts/run_rag_proxy.sh         # Start RAG proxy
cd backend && PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090
```

### **Workflow Operations**
```bash
./scripts/headless.sh validate --workflow <path>
./scripts/headless.sh run --workflow <path> --set thesis_topic="..."
./scripts/workflow_ctl.sh status --id <task_id>
```

### **Quality & Release**
```bash
cd backend && PYTHONPATH=. pytest               # Run tests
./scripts/release_smoke.sh                     # Full validation
./scripts/release_smoke.sh --with-runtime      # With live service probe
./scripts/test_rag_pipeline.py                 # RAG smoke test
```

### **Environment**
```bash
./scripts/shell_ml.sh            # Enter layflow-ml micromamba env
./scripts/project_status.sh      # System diagnostics
```

---

## 5. Environment Configuration

### **Critical Variables (.env)**
```bash
MONGODB_ROOT_USERNAME=      # Required (non-empty, not CHANGE_ME)
MONGODB_ROOT_PASSWORD=      # Required (non-empty, not CHANGE_ME)
DEBUG_MODE=false            # Required in non-debug mode
ALLOWED_ORIGINS=            # Required when DEBUG_MODE=false (no wildcards)
MONGODB_URL=127.0.0.1:27017
REDIS_DSN=redis://127.0.0.1:6383/0
MILVUS_URI=http://127.0.0.1:19530
MODEL_SERVER_URL=http://127.0.0.1:8005
LITELLM_PROXY_URL=http://127.0.0.1:4000/v1
```

### **Dependencies**
- `requirements.txt` / `requirements.nodocker.txt` (main)
- `requirements.headless.txt` / `requirements.headless_nodocker.txt`
- `pyrightconfig.json` (type checking excludes data directories)

---

## 6. Critical Findings & Functional Risks

### ⚠️ **Credential Validation Needed**
1. **Check credential functionality**: Verify if exposed credentials are still valid and required for system operation
   - MongoDB password in `.env` (local deployment, likely functional)
   - LiteLLM master key (used in `.env`, `debug_wiring.py`, `INFRASTRUCTURE.md`) - verify API access
2. **Hardcoded fallback review**: `deploy_v3.py` lines 132, 146 have fallback API key `layra-cliproxyapi-key` - verify if this default is functional or should be removed
3. **Documentation cleanup**: Replace example key in `INFRASTRUCTURE.md` with placeholder for clarity

### ⚠️ **Code Quality Issues Affecting Functionality**
1. **196 type errors** (Pyright) - WorkflowGraph subscripting, SSE awaitables - may cause runtime failures
2. **153 lint issues** - Mostly unused imports/variables - may indicate dead code
3. **Formatting needed** - Many files violate Ruff formatting rules - affects maintainability

### ✅ **Operational Status**
- **All infrastructure services running** (MongoDB, Redis, Milvus)
- **Model Server + RAG Proxy healthy**
- **Test suite fully passing**
- **No version control** (not a git repository)

---

## 7. Anti-Patterns & Conventions

### **Security Guardrails**
- Never set `ALLOWED_ORIGINS=*` outside debug mode
- Never skip `CodeScanner` before sandbox execution  
- Never use `eval()` directly (use `safe_eval()` with `__builtins__={}`)
- Never commit real secrets in workflow JSON exports

### **Architectural Patterns**
- **SSOT**: `.env` at repo root, workflow templates in `backend/app/engine/templates/`
- **No test doubles**: Explicit policy against mocks/fakes
- **Repository pattern**: Always use `RepositoryManager`, never direct DB clients
- **Workflow separation**: Engine (`app/workflow/`) vs Assets (`app/workflows/`)

---

## 8. Next Steps (Priority Order)

### **P1: Functional Validation**
1. Start main API: `cd backend && PYTHONPATH=. uvicorn app.main:app --host 127.0.0.1 --port 8090`
2. Verify credential functionality: Test MongoDB connection and LiteLLM API access
3. Test RAG pipeline: `./scripts/test_rag_pipeline.py`

### **P2: Code Quality**
1. Fix 196 type errors (Pyright) - address WorkflowGraph subscripting, SSE awaitables
2. Run `ruff check app/ --fix` (114 auto-fixable issues)
3. Apply `ruff format app/` to standardize formatting

### **P3: System Validation**
1. Run release smoke: `./scripts/release_smoke.sh --with-runtime`
2. Test workflow execution: `./scripts/headless.sh run` with sample workflow

### **P4: Credential Cleanup (if affecting functionality)**
1. Replace hardcoded example in documentation with placeholder
2. Verify hardcoded fallback in `deploy_v3.py` is functional or remove
3. Archive or clean up `debug_wiring.py` if no longer needed

---

## 9. Service Summary Matrix

| Component | Status | Health | Notes |
|-----------|--------|--------|-------|
| MongoDB | ✅ Running | Verified | Port 27017, local auth |
| Redis | ✅ Running | 2 keys | Port 6383, no password |
| Milvus | ✅ Running | 9 collections | Port 19530, vector search operational |
| Model Server | ✅ Running | Healthy | Port 8005, ColQwen2.5 embeddings |
| RAG Proxy | ✅ Running | Healthy | Port 8088, connected to all services |
| Main API | ❌ Not running | N/A | Requires manual start (port 8090) |
| Tests | ✅ 100% pass | 13% coverage | No test doubles policy enforced |
| Credentials | ⚠️ Needs validation | Functional check | Verify MongoDB password, LiteLLM key still work |
| Code Quality | ⚠️ Needs attention | 196 type errors | May impact functionality |

---

**Generated**: 2026-02-23 17:06:00  
**Scan Duration**: 2 minutes  
**Agents Used**: Context Cartographer, Test Runner Sheriff, Secret Sentinel  
**Focus Area**: Repository-only (no MCP tools)  
**Note**: Security findings treated as functional validation only - credentials checked for operational status, not rotated unless impacting functionality.