# Models

Pydantic models for domain entities and shared data structures.

## STRUCTURE
```
models/
├── __init__.py
├── shared.py           # TurnOutput, UserMessage (cross-domain)
├── workflow.py         # Workflow, TestFunctionCode, TestConditionNode
├── chatflow.py         # ChatflowCreate, ChatflowOutput, ChatflowSummary
├── conversation.py     # ConversationCreate, TurnInput, ConversationOutput
├── knowledge_base.py  # KnowledgeBaseCreate, KnowledgeBaseSummary
└── model_config.py    # ModelConfigBase, ModelCreate, ModelUpdate
```

## WHERE TO LOOK
| Task | File |
|------|------|
| Conversation data | `conversation.py` |
| Workflow definitions | `workflow.py` |
| Chat state | `chatflow.py` |
| KB metadata | `knowledge_base.py` |
| LLM config | `model_config.py` |

## CONVENTIONS
- Models are **request/response** shapes, not DB documents
- DB schemas live in `db/repositories/`
- Use `Field(...)` for validation constraints

## ANTI-PATTERNS
- Don't store DB documents in models/ - use repository classes
- Don't add business logic to Pydantic models
