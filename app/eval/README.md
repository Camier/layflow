# Eval Guide

Last updated: 2026-02-26

Purpose:
- Index evaluation dataset, scoring, and gate utilities.

## Core Modules

- `app/eval/dataset.py`
- `app/eval/labeler.py`
- `app/eval/metrics.py`
- `app/eval/query_generator.py`
- `app/eval/runner.py`
- `app/eval/gate.py`
- `app/eval/types.py`

## Config Assets

- `app/eval/config/dataset_dev.jsonl`
- `app/eval/config/ground_truth.json`
- `app/eval/config/ground_truth_manifest.yaml`
- `app/eval/config/thresholds.yaml`

## Eval Artifacts

- `app/eval/RESULTS.md` (latest approved or release-candidate baseline metrics)
- `app/eval/experiments.md` (chronological experiment log and decisions)
- Keep both files versioned for reproducibility and release audits.

## Notes

- Treat eval config files as versioned inputs for reproducible scoring.
