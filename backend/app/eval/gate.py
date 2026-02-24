"""Evaluation gate helpers for CI and local quality checks.

This module compares aggregated evaluation metrics against configured thresholds.
It is intentionally lightweight so it can be imported by CLI tooling without
connecting to external systems until execution time.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


DEFAULT_THRESHOLDS_PATH = Path(__file__).resolve().parent / "config" / "thresholds.yaml"

_METRIC_COMPARATORS: dict[str, str] = {
    "recall_at_k": ">=",
    "mrr": ">=",
    "p95_latency_ms": "<=",
    "error_rate": "<=",
}


@dataclass(frozen=True)
class GateCheck:
    metric: str
    comparator: str
    threshold: float
    actual: float
    passed: bool


@dataclass(frozen=True)
class EvalGateResult:
    run_id: str
    dataset_id: str
    stage: str | None
    thresholds_path: str
    metrics: dict[str, Any]
    checks: list[GateCheck]
    missing_metrics: list[str]

    @property
    def passed(self) -> bool:
        if self.missing_metrics:
            return False
        return all(check.passed for check in self.checks)


def _parse_scalar(value: str) -> Any:
    lower = value.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]

    try:
        return int(value)
    except ValueError:
        pass

    try:
        return float(value)
    except ValueError:
        return value


def _load_yaml_mapping_fallback(path: Path) -> dict[str, Any]:
    """Parse a minimal YAML subset (nested mappings + scalar values)."""
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]

    for lineno, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        # Keep values like "http://..." intact while removing inline comments.
        if " #" in raw_line:
            raw_line = raw_line.split(" #", 1)[0].rstrip()

        indent = len(raw_line) - len(raw_line.lstrip(" "))
        content = raw_line.strip()
        if ":" not in content:
            raise ValueError(
                f"Invalid YAML line {lineno} in {path}: expected 'key: value'"
            )

        key, value = content.split(":", 1)
        key = key.strip()
        value = value.strip()

        while stack and indent <= stack[-1][0]:
            stack.pop()
        if not stack:
            raise ValueError(
                f"Invalid indentation on line {lineno} in {path}: '{raw_line}'"
            )

        parent = stack[-1][1]
        if value == "":
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
            continue

        parent[key] = _parse_scalar(value)

    return root


def _load_thresholds_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Threshold config not found: {path}")

    try:
        import yaml  # type: ignore
    except ModuleNotFoundError:
        data = _load_yaml_mapping_fallback(path)
    else:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        data = loaded if isinstance(loaded, dict) else {}

    if not isinstance(data, dict):
        raise ValueError(f"Invalid thresholds config format in {path}")
    return data


def _to_float(metric: str, raw: Any) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Threshold '{metric}' must be numeric, got: {raw!r}") from exc


def load_retrieval_thresholds(
    thresholds_path: Path | str = DEFAULT_THRESHOLDS_PATH,
    stage: str | None = "production",
) -> dict[str, float]:
    path = Path(thresholds_path)
    config = _load_thresholds_config(path)

    retrieval = config.get("retrieval")
    if not isinstance(retrieval, Mapping):
        raise ValueError(
            f"Thresholds config {path} is missing a top-level 'retrieval' mapping"
        )

    merged: dict[str, float] = {}
    for metric, value in retrieval.items():
        merged[str(metric)] = _to_float(str(metric), value)

    if stage and stage.lower() != "none":
        stages = config.get("stages")
        if not isinstance(stages, Mapping):
            raise ValueError(f"Thresholds config {path} is missing top-level 'stages'")

        stage_cfg = stages.get(stage)
        if not isinstance(stage_cfg, Mapping):
            available = ", ".join(sorted(str(name) for name in stages.keys()))
            raise ValueError(
                f"Unknown stage '{stage}' in {path}. Available stages: {available}"
            )
        for metric, value in stage_cfg.items():
            merged[str(metric)] = _to_float(str(metric), value)

    return merged


def _extract_metric(metrics: Mapping[str, Any], metric_name: str) -> float | None:
    if metric_name == "recall_at_k":
        raw = metrics.get("recall_at_k", metrics.get("recall"))
    elif metric_name == "error_rate":
        raw = metrics.get("error_rate")
        if raw is None:
            total = metrics.get("queries_total")
            failed = metrics.get("queries_failed")
            if (
                isinstance(total, (int, float))
                and total > 0
                and isinstance(failed, (int, float))
            ):
                raw = failed / total
    else:
        raw = metrics.get(metric_name)

    if raw is None:
        return None
    if not isinstance(raw, (int, float)):
        return None
    return float(raw)


def evaluate_metrics_against_thresholds(
    metrics: Mapping[str, Any],
    thresholds: Mapping[str, float],
) -> tuple[list[GateCheck], list[str]]:
    checks: list[GateCheck] = []
    missing_metrics: list[str] = []

    for metric_name, threshold in thresholds.items():
        actual = _extract_metric(metrics, metric_name)
        if actual is None:
            missing_metrics.append(metric_name)
            continue

        comparator = _METRIC_COMPARATORS.get(metric_name, ">=")
        if comparator == "<=":
            passed = actual <= threshold
        else:
            passed = actual >= threshold

        checks.append(
            GateCheck(
                metric=metric_name,
                comparator=comparator,
                threshold=float(threshold),
                actual=actual,
                passed=passed,
            )
        )

    return checks, missing_metrics


async def run_eval_gate(
    dataset_id: str,
    eval_config: Mapping[str, Any],
    thresholds_path: Path | str = DEFAULT_THRESHOLDS_PATH,
    stage: str | None = "production",
) -> EvalGateResult:
    """Execute a retrieval evaluation run and apply threshold gate checks."""
    # Lazy import keeps CLI startup light for --help and avoids hard dependency
    # initialization until execution is requested.
    from app.eval.runner import run_evaluation

    eval_run = await run_evaluation(dataset_id=dataset_id, config=dict(eval_config))
    thresholds = load_retrieval_thresholds(thresholds_path=thresholds_path, stage=stage)
    checks, missing_metrics = evaluate_metrics_against_thresholds(
        metrics=eval_run.metrics,
        thresholds=thresholds,
    )

    return EvalGateResult(
        run_id=eval_run.id,
        dataset_id=eval_run.dataset_id,
        stage=stage,
        thresholds_path=str(Path(thresholds_path)),
        metrics=dict(eval_run.metrics),
        checks=checks,
        missing_metrics=missing_metrics,
    )
