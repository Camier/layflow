# Eval Guide

Last updated: 2026-02-19

Purpose:
- Index evaluation dataset, scoring, and gate utilities.

## Core Modules

- `backend/app/eval/dataset.py`
- `backend/app/eval/labeler.py`
- `backend/app/eval/metrics.py`
- `backend/app/eval/query_generator.py`
- `backend/app/eval/runner.py`
- `backend/app/eval/gate.py`
- `backend/app/eval/types.py`

## Config Assets

- `backend/app/eval/config/dataset_dev.jsonl`
- `backend/app/eval/config/ground_truth.json`
- `backend/app/eval/config/ground_truth_manifest.yaml`
- `backend/app/eval/config/thresholds.yaml`

## Notes

- Treat eval config files as versioned inputs for reproducible scoring.
