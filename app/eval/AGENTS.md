# Evaluation Module

RAG retrieval evaluation with IR metrics (MRR, NDCG, Precision, Recall).

## STRUCTURE
```
eval/
├── __init__.py          # Exports: EvalResult, MetricsSummary, metric functions
├── types.py             # Dataclasses: EvalResult, MetricsSummary, PerQueryResult
├── metrics.py           # IR metric implementations (MRR, NDCG, P@k, R@k)
├── dataset.py           # EvalDataset CRUD via repository
├── query_generator.py   # Query generation from ground truth
├── labeler.py           # Relevance labeling utilities
├── runner.py            # Main evaluation runner with timing breakdown
└── gate.py              # Eval readiness/quality gate checks
```

## WHERE TO LOOK
| Task | File | Notes |
|------|------|-------|
| Run evaluation | `runner.py:run_evaluation()` | Main entry; returns MetricsSummary + stores EvalRun |
| Add metric | `metrics.py` | Implement function, add to `compute_all_metrics()` |
| Dataset CRUD | `dataset.py` | EvalDatasetRepository wraps MongoDB |
| Timing breakdown | `runner.py:115-131` | Embed, candidate_gen, vector_fetch, maxsim_rerank, total_search |
| Percentile stats | `runner.py:78-89` | `_percentile()` helper for p50/p95/p99 |

## CONVENTIONS
- Ground truth: list of `{doc_id, page_numbers, relevance}` dicts
- Metrics computed per-query then aggregated (mean, p50, p95, p99)
- All timing in milliseconds
- Results stored via `EvalRunRepository` for historical comparison

## EXPORTS (from __init__.py)
```python
EvalResult, MetricsSummary,
mean_reciprocal_rank, ndcg_at_k, precision_at_k, recall_at_k, compute_all_metrics
```
