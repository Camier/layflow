# Refine Log Schema

This schema defines structured logs for Coverage Loop and Sequencing Loop passes.

## coverage_report

```json
{
  "coverage_iter": 0,
  "max_coverage_iter": 2,
  "total_targets": 0,
  "targets": [
    {
      "chapter_id": "ch_01",
      "section_id": "sec_01",
      "subsection_id": "sub_01",
      "title": "Subsection title",
      "missing": ["objective", "questions", "kb_queries"]
    }
  ]
}
```

## coverage_patch_log (in `micro_outline._coverage_patch_log`)

```json
{
  "action": "insert_subsection|insert_section|normalize_terms|add_evidence_slots",
  "target_id": "sub_01",
  "success": true
}
```

## sequencing_score

```json
{
  "sequencing_iter": 0,
  "max_sequencing_iter": 2,
  "issues_count": 0,
  "issues": [
    {
      "severity": "high|medium|low",
      "issue_type": "dependency_gap|duplication|logical_jump|missing_transition",
      "target_ids": ["sub_01"],
      "description": "Issue detail",
      "suggested_fix": "Fix detail"
    }
  ]
}
```

## sequencing_patch_log (in `micro_outline._sequencing_patch_log`)

```json
{
  "action": "move_subsection|merge_subsections|add_bridge|rename",
  "target_id": "sub_01",
  "success": true
}
```

## bridges and validation

`micro_outline._bridges[]`

```json
{
  "from_id": "ch_01",
  "to_id": "ch_02",
  "transition": "Transition text",
  "rationale": "Why this transition is needed"
}
```

`bridging_validation_errors[]`

```json
{
  "type": "missing_chapter_opener|missing_chapter_closer|missing_inter_chapter_bridges",
  "chapter_id": "ch_01"
}
```
