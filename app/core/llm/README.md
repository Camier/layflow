# Core LLM Services

This package provides unified LLM services for both RAG chat and workflow operations.

## Architecture

The `ChatService` class serves as the main facade, orchestrating several focused components:

```
ChatService (facade)
├── RetrievalOrchestrator  - RAG embedding, search, candidate selection
├── EvidenceAssembler      - Evidence ledger construction, image attachment
├── MessageBuilder         - Chat history, content assembly
├── LLMClient             - OpenAI streaming/non-streaming calls
├── CitationGateProcessor - Citation validation/repair (workflow mode)
└── ChatPersistence       - DB persistence for turns
```

## Modules

### `chat_service.py` (Facade)
Main entry point providing `ChatService.create_chat_stream()` async generator.

Supports two modes:
- **RAG mode**: Fetches model_config from database via conversation_id
- **Workflow mode**: Receives model_config as parameter for node configuration

### `retrieval_orchestrator.py`
Handles RAG retrieval operations:
- `perform_retrieval()` - Execute vector search against knowledge bases
- `select_retrieval_candidates()` - Filter and rank candidates by score threshold
- `enrich_with_metadata()` - Attach file/page metadata to hits

### `evidence_assembler.py`
Builds citation-grade evidence for prompts:
- `assemble_evidence_blocks()` - Second-stage MAX_SIM block retrieval
- `build_evidence_ledger()` - Create ledger from Milvus hits
- `hydrate_evidence_ledger()` - Load full text from DataLab
- `extract_evidence_images()` - Attach base64 images for VLMs
- `format_evidence_for_prompt()` - Create prompt-ready text

### `message_builder.py`
Assembles message arrays for LLM calls:
- `MessageBuilder` class for building complete message arrays
- `load_chat_history()` - Fetch parent messages from DB
- `build_system_message()` - System prompt handling
- `build_user_message()` - User content with images

### `llm_client.py`
Low-level LLM API operations:
- `create_openai_client()` - Initialize AsyncOpenAI client
- `call_llm_streaming()` - Stream response chunks
- `call_llm_non_streaming()` - Single response call
- `is_zhipu_endpoint()` - Detect Zhipu/Z.ai API limitations

### `citation_gate.py`
Citation integrity validation (workflow mode only):
- `CitationGateProcessor` - Main processor class
- `validate_citations_in_text()` - Check for unknown evidence IDs
- `repair_citations_once()` - Attempt automatic repair via LLM
- `run_citation_gate()` - Full validation + repair cycle

### `chat_persistence.py`
Database persistence:
- `save_chatflow_turn()` - Persist workflow chat turns
- `save_conversation_turn()` - Persist RAG chat turns
- `determine_status()` - Calculate turn status (completed/failed/aborted)

### `param_normalizers.py`
Parameter validation utilities (pre-existing):
- `normalize_temperature()`, `normalize_max_length()`, etc.
- `build_optional_openai_args()` - Construct API kwargs

## Usage

```python
from app.core.llm import ChatService

# RAG mode
async for chunk in ChatService.create_chat_stream(
    user_message_content=message_obj,
    message_id="msg-123",
):
    yield chunk

# Workflow mode
async for chunk in ChatService.create_chat_stream(
    user_message_content=node_input,
    model_config={"model_name": "gpt-4", ...},
    message_id="node-msg-456",
    is_workflow=True,
):
    yield chunk
```

## Import Paths

All components are re-exported from `app.core.llm`:

```python
from app.core.llm import (
    ChatService,
    perform_retrieval,
    assemble_evidence_blocks,
    MessageBuilder,
    create_openai_client,
    CitationGateProcessor,
    ChatPersistence,
)
```
