# Workflow Output Generation

## Overview

The Layflow workflow engine generates output artifacts directly during execution. The output consists of:

1. **Raw data files** - JSON stored in `workflow_output/`
2. **Formatted Markdown** - Human-readable thesis plans

## Output Location

```
workflow_output/
├── sceletium_thesis_data.json      # Raw workflow data (JSON)
├── sceletium_thesis_full.md        # Formatted document (Markdown)
├── sceletium_thesis_outline.md     # Structured plan (Markdown)
├── format_thesis_output.py         # Optional: post-process utilities
└── apply_fixes.py                  # Optional: fix code nodes
```

## How Output is Generated

### During Workflow Execution

The workflow engine automatically writes output files when the `n17_exp` (Export TOC) code node executes:

```json
{
  "id": "n17_exp",
  "type": "code",
  "data": {
    "name": "Export TOC",
    "code": "# Export TOC (Layra Protocol)\ndef main(inputs):\n    # ... exports TOC as markdown and blueprint JSON ...\n```

The `exports` variable contains:
- `toc_md` - Markdown table of contents
- `blueprint_json` - JSON representation of the micro outline

### Post-Processing (Optional)

The `format_thesis_output.py` and `apply_fixes.py` scripts are **not required** for normal operation. They are utility scripts for:

- **format_thesis_output.py**: Re-format raw JSON into polished Markdown
- **apply_fixes.py**: Apply Lanra Protocol compliance fixes to workflow code nodes

## Output Structure

The generated Markdown includes:
- **Title**: Thesis topic
- **Metadata**: Degree, language, format, page count, citation style
- **Fils rouges**: Thread lines (8 research axes with queries/signals)
- **Plan détaillé**: Detailed chapter/section/subsection hierarchy
- **Axes de recherche**: Full research axis details with RAG queries
- **Critères de qualité**: Quality gates table

## Current Output Status

| Component | Generated | Notes |
|-----------|-----------|-------|
| Seed axes | ✅ | 8 research themes with suggested queries |
| KB map | ✅ | Themes, concepts, methods, datasets, debates, sources |
| Metadata | ✅ | Degree, language, format, citation style |
| Full Markdown | ✅ | `sceletium_thesis_full.md` (5589 bytes) |
| Outline Markdown | ✅ | `sceletium_thesis_outline.md` (4187 bytes) |

## Available Output Files

### sceletium_thesis_data.json
Raw workflow data including:
- `global_variables`: All execution variables
- `seed_axes`: Array of 8 research axes
- `macro_outline`: Chapter structure
- `micro_outline`: Detailed section/subsection data

### sceletium_thesis_full.md
Complete formatted document (~5.5KB) with all sections including:
- Detailed research axes with queries
- Quality gates table
- Mermaid dependency graph

### sceletium_thesis_outline.md
Concise outline (~4KB) with:
- Metadata table
- Fils rouges
- Chapter hierarchy
- Research axes summary

## Troubleshooting

### Missing Output Files

If output files are missing:
1. Check that workflow completed successfully
2. Verify `n17_exp` node executed (check Redis checkpoints)
3. Look for error logs around the export phase

### Output Not Updated

Output is generated during workflow execution. To regenerate:
```bash
micromamba run -n layflow-ml scripts/headless.sh run \
  --workflow backend/app/engine/templates/workflow_v5_CONFIGURED_FIXED_SANITIZED.json
```

---

**Last updated:** 2026-02-22  
**Output format:** Markdown (pandoc-compatible)  
**Default language:** French
