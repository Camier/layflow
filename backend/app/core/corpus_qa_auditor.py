from __future__ import annotations
"""Corpus QA auditor for extraction outputs (read-only scan).
  backend/data/extractions/<doc_dir>/
(for example a markdown report and a JSON summary).
- Read-only access to data directory (no mutation).
- Fast enough for local runs (stream JSONL where possible).
- Minimal dependencies (stdlib-only).
"""

import json  # noqa: E402
import re  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from html import unescape as html_unescape  # noqa: E402
from pathlib import Path  # noqa: E402
from random import Random  # noqa: E402
from typing import Any, Iterable  # noqa: E402


_TAG_RE = re.compile(r"<[^>]+>")
_HEX_RE = re.compile(r"\b[0-9a-f]{8,}\b", re.IGNORECASE)
_NUM_RE = re.compile(r"\b\d+(\.\d+)?\b")
_WS_RE = re.compile(r"\s+")


def html_to_text(html: str) -> str:
    """Best-effort HTML -> plain text for chunk length stats.

    Extraction blocks in `rag/chunks.jsonl` store HTML but not plain text. For QA,
    we derive a text approximation by stripping tags and unescaping entities.
    """
    if not html:
        return ""
    # Preserve some structure before stripping tags.
    s = html.replace("<br/>", "\n").replace("<br>", "\n")
    s = s.replace("</p>", "\n").replace("</h1>", "\n").replace("</h2>", "\n")
    s = _TAG_RE.sub("", s)
    s = html_unescape(s)
    return s


def normalize_error_message(msg: str) -> str:
    """Normalize error messages for clustering.

    The goal is stable grouping, not perfect canonicalization.
    """
    if not msg:
        return ""
    s = msg.strip()
    s = _HEX_RE.sub("<HEX>", s)
    s = _NUM_RE.sub("<N>", s)
    s = _WS_RE.sub(" ", s)
    # Keep clusters reasonably short to avoid huge keys in JSON.
    if len(s) > 240:
        s = s[:240] + "..."
    return s


@dataclass
class ReservoirSampler:
    """Uniform reservoir sampling for streaming percentiles."""

    k: int
    seed: int = 0
    _rng: Random = field(init=False, repr=False)
    n_seen: int = 0
    sample: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._rng = Random(self.seed)

    def add(self, v: int) -> None:
        self.n_seen += 1
        if self.k <= 0:
            return
        if len(self.sample) < self.k:
            self.sample.append(v)
            return
        j = self._rng.randrange(self.n_seen)
        if j < self.k:
            self.sample[j] = v


@dataclass
class LengthStatsAccumulator:
    """Accumulate length stats for a stream of non-negative ints."""

    sample_k: int = 500_000
    sampler: ReservoirSampler = field(init=False)
    n: int = 0
    total: int = 0
    min_v: int | None = None
    max_v: int | None = None

    def __post_init__(self) -> None:
        self.sampler = ReservoirSampler(k=self.sample_k)

    def add(self, v: int) -> None:
        if v < 0:
            return
        self.n += 1
        self.total += v
        if self.min_v is None or v < self.min_v:
            self.min_v = v
        if self.max_v is None or v > self.max_v:
            self.max_v = v
        self.sampler.add(v)

    def to_summary(self) -> dict[str, Any]:
        if self.n == 0:
            return {
                "n": 0,
                "min": None,
                "max": None,
                "mean": None,
                "p50": None,
                "p90": None,
                "p95": None,
                "p99": None,
                "sampling": {"enabled": False, "k": self.sample_k, "n_seen": 0},
            }

        mean = self.total / self.n
        sample = list(self.sampler.sample)
        sample.sort()

        def pct(p: float) -> int | None:
            if not sample:
                return None
            # Nearest-rank method over the sample.
            idx = int(round((p / 100.0) * (len(sample) - 1)))
            idx = max(0, min(len(sample) - 1, idx))
            return int(sample[idx])

        return {
            "n": self.n,
            "min": self.min_v,
            "max": self.max_v,
            "mean": mean,
            "p50": pct(50),
            "p90": pct(90),
            "p95": pct(95),
            "p99": pct(99),
            "sampling": {
                "enabled": self.n > self.sample_k,
                "k": self.sample_k,
                "n_seen": self.sampler.n_seen,
            },
        }


@dataclass
class DocOffender:
    doc_dir: str
    doc_id: str | None
    metric: str
    value: int


def _safe_json_load(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return None, f"{e.__class__.__name__}:{e}"
    if not isinstance(data, dict):
        return None, f"ValueError:expected_object_got:{type(data)}"
    return data, None


def _iter_jsonl(path: Path) -> Iterable[tuple[dict[str, Any] | None, str | None]]:
    """Yield (obj, err) per line; never raises due to JSON parse errors."""
    try:
        with path.open("r", encoding="utf-8") as f:
            for raw in f:
                if not raw.strip():
                    continue
                try:
                    obj = json.loads(raw)
                except Exception as e:
                    yield None, f"{e.__class__.__name__}:{e}"
                    continue
                if not isinstance(obj, dict):
                    yield None, f"ValueError:expected_object_got:{type(obj)}"
                    continue
                yield obj, None
    except Exception as e:
        yield None, f"{e.__class__.__name__}:{e}"


def _read_small_text(path: Path, max_bytes: int = 4096) -> str | None:
    try:
        b = path.read_bytes()
    except Exception:
        return None
    if len(b) > max_bytes:
        b = b[:max_bytes]
    try:
        return b.decode("utf-8", errors="replace").strip() or None
    except Exception:
        return None


def audit_extractions_dir(
    input_dir: Path,
    *,
    min_derived_text_len: int = 150,
    long_derived_text_len: int = 5000,
    top_k: int = 10,
    length_sample_k: int = 500_000,
    max_docs: int | None = None,
) -> dict[str, Any]:
    """Scan `input_dir` (directory of extraction outputs) and return summary dict."""
    started_at = datetime.now(timezone.utc)

    docs = sorted([p for p in input_dir.iterdir() if p.is_dir()])
    if max_docs is not None:
        docs = docs[:max_docs]

    html_len_stats = LengthStatsAccumulator(sample_k=length_sample_k)
    derived_text_len_stats = LengthStatsAccumulator(sample_k=length_sample_k)

    docs_total = 0
    docs_with_chunks = 0
    docs_with_validation = 0
    docs_with_errors = 0
    docs_missing_rag_chunks = 0

    # For "top offenders".
    offenders_by_validation_errors: list[DocOffender] = []
    offenders_by_error_lines: list[DocOffender] = []
    offenders_by_short_chunks: list[DocOffender] = []
    offenders_by_empty_chunks: list[DocOffender] = []

    # Validation stats.
    validation_total_errors = 0
    validation_total_warnings = 0
    validation_code_counts: dict[tuple[str, str], int] = {}
    validation_template_counts: dict[str, int] = {}
    validation_read_errors: int = 0

    # Errors JSONL clustering.
    errors_total_lines = 0
    errors_unique_events = 0
    error_clusters: dict[str, dict[str, Any]] = {}
    errors_read_errors: int = 0

    # Chunk stats.
    chunks_total_blocks = 0
    chunks_empty_derived = 0
    chunks_short_derived = 0
    chunks_long_derived = 0
    chunks_json_decode_errors = 0

    def _push_top(lst: list[DocOffender], item: DocOffender) -> None:
        lst.append(item)
        lst.sort(key=lambda x: (-x.value, x.doc_dir))
        if len(lst) > top_k:
            del lst[top_k:]

    for doc_dir in docs:
        docs_total += 1

        doc_id = _read_small_text(doc_dir / "raw" / "doc_id.txt")

        chunks_jsonl = doc_dir / "rag" / "chunks.jsonl"
        doc_blocks = 0
        doc_empty = 0
        doc_short = 0
        doc_long = 0
        doc_chunk_parse_errors = 0

        if chunks_jsonl.exists():
            docs_with_chunks += 1
            for obj, err in _iter_jsonl(chunks_jsonl):
                if err is not None:
                    doc_chunk_parse_errors += 1
                    chunks_json_decode_errors += 1
                    continue
                assert obj is not None
                html = obj.get("html")
                if not isinstance(html, str):
                    html = ""
                derived = html_to_text(html).strip()

                html_len = len(html)
                derived_len = len(derived)

                html_len_stats.add(html_len)
                derived_text_len_stats.add(derived_len)

                doc_blocks += 1
                chunks_total_blocks += 1

                if derived_len == 0:
                    doc_empty += 1
                    chunks_empty_derived += 1
                if derived_len < min_derived_text_len:
                    doc_short += 1
                    chunks_short_derived += 1
                if derived_len > long_derived_text_len:
                    doc_long += 1
                    chunks_long_derived += 1
        else:
            docs_missing_rag_chunks += 1

        if doc_empty:
            _push_top(
                offenders_by_empty_chunks,
                DocOffender(
                    doc_dir=doc_dir.name,
                    doc_id=doc_id,
                    metric="empty_chunks_derived_text",
                    value=doc_empty,
                ),
            )
        if doc_short:
            _push_top(
                offenders_by_short_chunks,
                DocOffender(
                    doc_dir=doc_dir.name,
                    doc_id=doc_id,
                    metric=f"short_chunks_lt_{min_derived_text_len}_derived_text",
                    value=doc_short,
                ),
            )

        # Validation report stats.
        validation_path = doc_dir / ".validation_report.json"
        if validation_path.exists():
            docs_with_validation += 1
            data, load_err = _safe_json_load(validation_path)
            if load_err is not None or data is None:
                validation_read_errors += 1
            else:
                errors = data.get("errors") or []
                warnings = data.get("warnings") or []
                template_counts = data.get("template_counts") or {}

                if isinstance(errors, list):
                    validation_total_errors += len(errors)
                    for issue in errors:
                        if not isinstance(issue, dict):
                            continue
                        code = issue.get("code")
                        severity = issue.get("severity") or "error"
                        if isinstance(code, str) and isinstance(severity, str):
                            validation_code_counts[(code, severity)] = (
                                validation_code_counts.get((code, severity), 0) + 1
                            )
                if isinstance(warnings, list):
                    validation_total_warnings += len(warnings)
                    for issue in warnings:
                        if not isinstance(issue, dict):
                            continue
                        code = issue.get("code")
                        severity = issue.get("severity") or "warning"
                        if isinstance(code, str) and isinstance(severity, str):
                            validation_code_counts[(code, severity)] = (
                                validation_code_counts.get((code, severity), 0) + 1
                            )
                if isinstance(template_counts, dict):
                    for k, v in template_counts.items():
                        if not isinstance(k, str):
                            continue
                        if isinstance(v, int):
                            validation_template_counts[k] = (
                                validation_template_counts.get(k, 0) + v
                            )

                _push_top(
                    offenders_by_validation_errors,
                    DocOffender(
                        doc_dir=doc_dir.name,
                        doc_id=doc_id,
                        metric="validation_errors",
                        value=len(errors) if isinstance(errors, list) else 0,
                    ),
                )

        # Errors JSONL stats.
        errors_path = doc_dir / ".errors.jsonl"
        if errors_path.exists():
            docs_with_errors += 1
            doc_lines = 0
            doc_unique: set[tuple[str | None, str]] = set()

            for obj, err in _iter_jsonl(errors_path):
                if err is not None:
                    errors_read_errors += 1
                    continue
                assert obj is not None
                doc_lines += 1
                errors_total_lines += 1

                chunk_id = obj.get("chunk_id")
                if not isinstance(chunk_id, str):
                    chunk_id = None

                raw_msg = obj.get("error") or obj.get("message") or ""
                if not isinstance(raw_msg, str):
                    raw_msg = str(raw_msg)
                norm = normalize_error_message(raw_msg)

                doc_unique.add((chunk_id, norm))

                cluster = error_clusters.get(norm)
                if cluster is None:
                    cluster = {
                        "count": 0,
                        "example_docs": [],
                        "example_chunks": [],
                    }
                    error_clusters[norm] = cluster
                cluster["count"] += 1

                # Keep bounded examples for the report/summary.
                if (
                    doc_dir.name not in cluster["example_docs"]
                    and len(cluster["example_docs"]) < 15
                ):
                    cluster["example_docs"].append(doc_dir.name)
                if chunk_id and len(cluster["example_chunks"]) < 15:
                    cluster["example_chunks"].append(chunk_id)

            errors_unique_events += len(doc_unique)
            _push_top(
                offenders_by_error_lines,
                DocOffender(
                    doc_dir=doc_dir.name,
                    doc_id=doc_id,
                    metric="errors_jsonl_lines",
                    value=doc_lines,
                ),
            )

    # Sort clusters by count desc.
    clusters_sorted = sorted(
        (
            {
                "cluster_key": k,
                "count": v["count"],
                "example_docs": v["example_docs"],
                "example_chunks": v["example_chunks"],
            }
            for k, v in error_clusters.items()
            if k
        ),
        key=lambda x: (-x["count"], x["cluster_key"]),
    )

    validation_codes_sorted = sorted(
        (
            {"code": code, "severity": severity, "count": count}
            for (code, severity), count in validation_code_counts.items()
        ),
        key=lambda x: (-x["count"], x["severity"], x["code"]),
    )

    def _offenders(lst: list[DocOffender]) -> list[dict[str, Any]]:
        return [
            {
                "doc_dir": o.doc_dir,
                "doc_id": o.doc_id,
                "metric": o.metric,
                "value": o.value,
            }
            for o in lst
            if o.value > 0
        ]

    finished_at = datetime.now(timezone.utc)

    return {
        "generated_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "input_dir": str(input_dir),
        "scan_limits": {
            "max_docs": max_docs,
            "top_k": top_k,
            "length_sample_k": length_sample_k,
        },
        "docs": {
            "total": docs_total,
            "with_rag_chunks_jsonl": docs_with_chunks,
            "missing_rag_chunks_jsonl": docs_missing_rag_chunks,
            "with_validation_report": docs_with_validation,
            "with_errors_jsonl": docs_with_errors,
        },
        "chunks": {
            "total_blocks": chunks_total_blocks,
            "json_decode_errors": chunks_json_decode_errors,
            "derived_text_empty_blocks": chunks_empty_derived,
            "derived_text_short_blocks": chunks_short_derived,
            "derived_text_long_blocks": chunks_long_derived,
            "thresholds": {
                "min_derived_text_len": min_derived_text_len,
                "long_derived_text_len": long_derived_text_len,
            },
            "length_stats": {
                "html_len": html_len_stats.to_summary(),
                "derived_text_len": derived_text_len_stats.to_summary(),
                "note": "derived_text_len is computed via HTML tag-stripping + entity unescape.",
            },
        },
        "validation": {
            "docs_with_report": docs_with_validation,
            "total_errors": validation_total_errors,
            "total_warnings": validation_total_warnings,
            "read_errors": validation_read_errors,
            "codes": validation_codes_sorted[:50],
            "template_counts": dict(
                sorted(
                    validation_template_counts.items(), key=lambda kv: (-kv[1], kv[0])
                )[:100]
            ),
        },
        "errors_jsonl": {
            "docs_with_errors": docs_with_errors,
            "total_lines": errors_total_lines,
            "unique_events": errors_unique_events,
            "read_errors": errors_read_errors,
            "clusters": clusters_sorted[:50],
        },
        "top_offenders": {
            "by_validation_errors": _offenders(offenders_by_validation_errors),
            "by_errors_jsonl_lines": _offenders(offenders_by_error_lines),
            "by_short_chunks": _offenders(offenders_by_short_chunks),
            "by_empty_chunks": _offenders(offenders_by_empty_chunks),
        },
    }


def render_audit_report(summary: dict[str, Any]) -> str:
    """Render a human-readable markdown report from `audit_extractions_dir()` output."""

    def j(v: Any) -> str:
        return json.dumps(v, ensure_ascii=True)

    docs = summary.get("docs", {})
    chunks = summary.get("chunks", {})
    validation = summary.get("validation", {})
    errors_jsonl = summary.get("errors_jsonl", {})
    offenders = summary.get("top_offenders", {})

    lines: list[str] = []
    lines.append("# Corpus QA Audit Report (Extraction Outputs)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{summary.get('generated_at')}`")
    lines.append(f"- Finished at (UTC): `{summary.get('finished_at')}`")
    lines.append(f"- Input dir: `{summary.get('input_dir')}`")
    lines.append(f"- Scan limits: `{j(summary.get('scan_limits'))}`")
    lines.append("")

    lines.append("## Coverage")
    lines.append("")
    lines.append(f"- Docs total: `{docs.get('total')}`")
    lines.append(
        f"- Docs with `rag/chunks.jsonl`: `{docs.get('with_rag_chunks_jsonl')}`"
    )
    lines.append(
        f"- Docs missing `rag/chunks.jsonl`: `{docs.get('missing_rag_chunks_jsonl')}`"
    )
    lines.append(
        f"- Docs with `.validation_report.json`: `{docs.get('with_validation_report')}`"
    )
    lines.append(f"- Docs with `.errors.jsonl`: `{docs.get('with_errors_jsonl')}`")
    lines.append("")

    lines.append("## Chunk Stats (From rag/chunks.jsonl)")
    lines.append("")
    lines.append(
        "- Note: these extraction blocks store HTML (`html`) but not plain text. "
        "We compute `derived_text_len` by stripping tags and unescaping entities."
    )
    lines.append("")
    lines.append(f"- Total blocks: `{chunks.get('total_blocks')}`")
    lines.append(
        f"- JSON decode errors (chunks.jsonl): `{chunks.get('json_decode_errors')}`"
    )
    lines.append(
        f"- Empty derived-text blocks: `{chunks.get('derived_text_empty_blocks')}`"
    )
    lines.append(
        f"- Short derived-text blocks: `{chunks.get('derived_text_short_blocks')}`"
    )
    lines.append(
        f"- Long derived-text blocks: `{chunks.get('derived_text_long_blocks')}`"
    )
    lines.append(f"- Thresholds: `{j(chunks.get('thresholds'))}`")
    lines.append("")

    length_stats = (
        (chunks.get("length_stats") or {}) if isinstance(chunks, dict) else {}
    )
    html_len = length_stats.get("html_len") or {}
    dt_len = length_stats.get("derived_text_len") or {}
    lines.append("### Length Distribution")
    lines.append("")
    lines.append("| metric | n | min | p50 | p90 | p95 | p99 | max | mean | sampling |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for name, d in [("html_len", html_len), ("derived_text_len", dt_len)]:
        sampling = d.get("sampling") or {}
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    str(d.get("n")),
                    str(d.get("min")),
                    str(d.get("p50")),
                    str(d.get("p90")),
                    str(d.get("p95")),
                    str(d.get("p99")),
                    str(d.get("max")),
                    f"{d.get('mean'):.2f}"
                    if isinstance(d.get("mean"), (int, float))
                    else "None",
                    j(sampling),
                ]
            )
            + " |"
        )
    lines.append("")

    lines.append("## Validation Report Stats (.validation_report.json)")
    lines.append("")
    lines.append(f"- Docs with report: `{validation.get('docs_with_report')}`")
    lines.append(f"- Total errors: `{validation.get('total_errors')}`")
    lines.append(f"- Total warnings: `{validation.get('total_warnings')}`")
    lines.append(f"- Read/parse errors: `{validation.get('read_errors')}`")
    lines.append("")

    lines.append("### Top Validation Codes (First 20)")
    lines.append("")
    lines.append("| code | severity | count |")
    lines.append("|---|---|---:|")
    for row in (validation.get("codes") or [])[:20]:
        lines.append(
            f"| `{row.get('code')}` | `{row.get('severity')}` | `{row.get('count')}` |"
        )
    lines.append("")

    lines.append("### Top Validation Template Counts (First 20)")
    lines.append("")
    lines.append("| template | count |")
    lines.append("|---|---:|")
    tc = validation.get("template_counts") or {}
    if isinstance(tc, dict):
        for i, (k, v) in enumerate(tc.items()):
            if i >= 20:
                break
            lines.append(f"| `{k}` | `{v}` |")
    lines.append("")

    lines.append("## Errors JSONL Stats (.errors.jsonl)")
    lines.append("")
    lines.append(f"- Docs with errors file: `{errors_jsonl.get('docs_with_errors')}`")
    lines.append(f"- Total lines: `{errors_jsonl.get('total_lines')}`")
    lines.append(
        f"- Unique events (per-doc unique chunk_id+cluster): `{errors_jsonl.get('unique_events')}`"
    )
    lines.append(f"- Read/parse errors: `{errors_jsonl.get('read_errors')}`")
    lines.append("")

    lines.append("### Top Error Clusters (First 15)")
    lines.append("")
    lines.append("| cluster_key | count | example_docs |")
    lines.append("|---|---:|---|")
    for row in (errors_jsonl.get("clusters") or [])[:15]:
        ex_docs = row.get("example_docs") or []
        ex_docs_s = ", ".join(ex_docs[:5]) + (" ..." if len(ex_docs) > 5 else "")
        lines.append(
            f"| `{row.get('cluster_key')}` | `{row.get('count')}` | {ex_docs_s} |"
        )
    lines.append("")

    lines.append("## Top Offenders")
    lines.append("")
    for title, key in [
        ("By Validation Errors", "by_validation_errors"),
        ("By .errors.jsonl Lines", "by_errors_jsonl_lines"),
        ("By Short Chunks (Derived Text)", "by_short_chunks"),
        ("By Empty Chunks (Derived Text)", "by_empty_chunks"),
    ]:
        lines.append(f"### {title}")
        lines.append("")
        lines.append("| doc_dir | doc_id | value |")
        lines.append("|---|---|---:|")
        for row in (offenders.get(key) or [])[:10]:
            lines.append(
                f"| `{row.get('doc_dir')}` | `{row.get('doc_id')}` | `{row.get('value')}` |"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
