#!/usr/bin/env python3
import sys

file_path = "/LAB/@thesis/layflow/backend/app/core/llm/chat_service.py"
with open(file_path, "r") as f:
    lines = f.readlines()

# Remove the corrupted suffix from each line
corruption = "from app.core.rag.providers import VectorSearchHit"
cleaned_lines = []
for line in lines:
    # Remove all occurrences of the corruption suffix (may appear multiple times in line)
    # but keep the rest of the line intact
    cleaned = line.replace(corruption, "")
    cleaned_lines.append(cleaned)

# Now ensure VectorSearchHit is imported exactly once
# Look for existing import of VectorSearchHit in cleaned lines
import_found = False
for i, line in enumerate(cleaned_lines):
    if "VectorSearchHit" in line and ("import" in line or "from" in line):
        import_found = True
        break

if not import_found:
    # Find the import section (after the last import line before class ChatService)
    insert_idx = 0
    for i, line in enumerate(cleaned_lines):
        if line.strip().startswith("class ChatService:"):
            insert_idx = i
            break
    # Insert after the last import before class
    # We'll insert after the line that imports from provider_registry
    for i in range(insert_idx - 1, -1, -1):
        if "provider_registry" in cleaned_lines[i]:
            insert_idx = i + 1
            break
    cleaned_lines.insert(
        insert_idx, "from app.core.rag.providers import VectorSearchHit\n"
    )

# Write back
with open(file_path, "w") as f:
    f.writelines(cleaned_lines)

print(
    f"Cleaned {file_path}, removed {len(lines) - len(cleaned_lines)} corruption occurrences"
)
