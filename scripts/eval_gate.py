#!/usr/bin/env python3
"""Run retrieval evaluation and enforce metric thresholds for CI gating.

Exit codes:
- 0: gate passed
- 1: gate failed (threshold violations or missing required metrics)
- 2: execution/configuration error
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
for candidate in (REPO_ROOT, REPO_ROOT / "backend"):
    if (candidate / "app").is_dir():
        if str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        break

from app.eval.gate import DEFAULT_THRESHOLDS_PATH, EvalGateResult, run_eval_gate

try:
    DEFAULT_THRESHOLDS_DISPLAY = str(DEFAULT_THRESHOLDS_PATH.relative_to(REPO_ROOT))
except ValueError:
    DEFAULT_THRESHOLDS_DISPLAY = str(DEFAULT_THRESHOLDS_PATH)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run an evaluation dataset, compare aggregated retrieval metrics against "
            "thresholds, and return a CI-friendly exit code."
        ),
        epilog=(
            "Example:\n"
            "  PYTHONNOUSERSITE=1 python scripts/eval_gate.py "
            "--dataset-id <dataset-id> --stage production\n\n"
            "Threshold scope:\n"
            f"  This command enforces retrieval thresholds from "
            f"'{DEFAULT_THRESHOLDS_DISPLAY}' (plus stage overrides)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--dataset-id",
        required=True,
        help="Evaluation dataset ID to execute.",
    )
    parser.add_argument(
        "--stage",
        default="production",
        help=(
            "Threshold stage override from thresholds.yaml (default: production). "
            "Use 'none' to disable stage overrides and only apply base retrieval thresholds."
        ),
    )
    parser.add_argument(
        "--thresholds",
        type=Path,
        default=DEFAULT_THRESHOLDS_PATH,
        help=f"Threshold config file path (default: {DEFAULT_THRESHOLDS_PATH}).",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=10,
        help="Retrieval top_k used by the evaluation runner (default: 10).",
    )
    parser.add_argument(
        "--score-threshold",
        type=float,
        default=10.0,
        help="Minimum retrieval score threshold passed to the evaluation runner (default: 10).",
    )
    parser.add_argument(
        "--retrieval-mode",
        default=None,
        help=(
            "Optional retrieval mode override (e.g. dense, hybrid, sparse_then_rerank, "
            "dual_then_rerank, maxsim_embeddinglist)."
        ),
    )
    parser.add_argument(
        "--ef",
        type=int,
        default=None,
        help="Optional ef override forwarded to retrieval search.",
    )
    parser.add_argument(
        "--rag-max-query-vecs",
        type=int,
        default=None,
        help="Optional query vector cap forwarded to the evaluation runner.",
    )
    return parser


def _build_eval_config(args: argparse.Namespace) -> dict[str, Any]:
    config: dict[str, Any] = {
        "top_k": args.top_k,
        "score_threshold": args.score_threshold,
    }
    if args.retrieval_mode:
        config["retrieval_mode"] = args.retrieval_mode
    if args.ef is not None:
        config["ef"] = args.ef
    if args.rag_max_query_vecs is not None:
        config["rag_max_query_vecs"] = args.rag_max_query_vecs
    return config


def _print_gate_report(result: EvalGateResult) -> None:
    print("[eval-gate] run completed")
    print(f"[eval-gate] dataset_id={result.dataset_id}")
    print(f"[eval-gate] run_id={result.run_id}")
    print(f"[eval-gate] thresholds={result.thresholds_path}")
    print(f"[eval-gate] stage={result.stage or 'none'}")

    print("[eval-gate] checks:")
    for check in result.checks:
        status = "PASS" if check.passed else "FAIL"
        print(
            f"  {status} {check.metric}: actual={check.actual:.6f} "
            f"{check.comparator} threshold={check.threshold:.6f}"
        )

    if result.missing_metrics:
        print("[eval-gate] missing metrics required by thresholds:")
        for metric in result.missing_metrics:
            print(f"  MISSING {metric}")

    if result.passed:
        print("[eval-gate] GATE PASS")
    else:
        print("[eval-gate] GATE FAIL")


async def _run(args: argparse.Namespace) -> int:
    stage = None if args.stage.lower() == "none" else args.stage
    config = _build_eval_config(args)
    result = await run_eval_gate(
        dataset_id=args.dataset_id,
        eval_config=config,
        thresholds_path=args.thresholds,
        stage=stage,
    )
    _print_gate_report(result)
    return 0 if result.passed else 1


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

    try:
        return asyncio.run(_run(args))
    except KeyboardInterrupt:
        print("[eval-gate] interrupted", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"[eval-gate] ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
