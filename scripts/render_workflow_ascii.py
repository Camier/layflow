#!/usr/bin/env python3
"""Render workflow JSON templates as dynamic ASCII maps.

This is a read-only utility that prints:
1) A frontend-like lane view based on node position.x / position.y.
2) A flow-tree view with branch labels (condition/loop handles).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


NODE_TYPE_SHORT = {
    "start": "START",
    "vlm": "VLM",
    "code": "CODE",
    "loop": "LOOP",
    "condition": "COND",
}


@dataclass(frozen=True)
class Node:
    """Normalized workflow node."""

    node_id: str
    node_type: str
    name: str
    x: int
    y: int
    data: dict[str, Any]


@dataclass(frozen=True)
class Edge:
    """Normalized workflow edge."""

    source: str
    target: str
    source_handle: str


def _node_token(node: Node) -> str:
    node_type = NODE_TYPE_SHORT.get(node.node_type, node.node_type.upper())
    return f"[{node.node_id}|{node_type}|{node.name}]"


def _edge_exists(
    edges_set: set[tuple[str, str]],
    src_bucket: list[Node],
    dst_bucket: list[Node],
) -> bool:
    for src in src_bucket:
        for dst in dst_bucket:
            if (src.node_id, dst.node_id) in edges_set:
                return True
    return False


def _infer_positions(
    raw_nodes: list[dict[str, Any]],
    raw_edges: list[dict[str, Any]],
) -> dict[str, tuple[int, int]]:
    positions: dict[str, tuple[int, int] | None] = {}
    incoming: dict[str, list[str]] = {str(n["id"]): [] for n in raw_nodes}
    outgoing: dict[str, list[str]] = {str(n["id"]): [] for n in raw_nodes}

    for edge in raw_edges:
        src = str(edge["source"])
        dst = str(edge["target"])
        if src in outgoing:
            outgoing[src].append(dst)
        if dst in incoming:
            incoming[dst].append(src)

    for n in raw_nodes:
        node_id = str(n["id"])
        pos = n.get("position") or {}
        x = pos.get("x")
        y = pos.get("y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            positions[node_id] = (int(x), int(y))
        else:
            positions[node_id] = None

    for _ in range(len(raw_nodes)):
        changed = False
        for n in raw_nodes:
            node_id = str(n["id"])
            if positions[node_id] is not None:
                continue

            pred_positions = [
                positions[pred]
                for pred in incoming.get(node_id, [])
                if positions.get(pred) is not None
            ]
            succ_positions = [
                positions[succ]
                for succ in outgoing.get(node_id, [])
                if positions.get(succ) is not None
            ]

            if pred_positions:
                px = max(pos[0] for pos in pred_positions)
                py = int(round(sum(pos[1] for pos in pred_positions) / len(pred_positions)))
                positions[node_id] = (px + 300, py)
                changed = True
            elif succ_positions:
                sx = min(pos[0] for pos in succ_positions)
                sy = int(round(sum(pos[1] for pos in succ_positions) / len(succ_positions)))
                positions[node_id] = (sx - 300, sy)
                changed = True

        if not changed:
            break

    normalized: dict[str, tuple[int, int]] = {}
    for node_id, pos in positions.items():
        normalized[node_id] = pos if pos is not None else (0, 0)
    return normalized


def _load_workflow(path: Path) -> tuple[str, str, dict[str, Node], list[Edge]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw_nodes = payload.get("nodes")
    raw_edges = payload.get("edges")
    start_node = str(payload.get("start_node", "")).strip()
    workflow_name = str(payload.get("workflow_name", path.stem))

    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        raise ValueError(f"{path}: expected 'nodes' and 'edges' as lists")
    if not start_node:
        raise ValueError(f"{path}: missing start_node")

    positions = _infer_positions(raw_nodes, raw_edges)
    nodes: dict[str, Node] = {}
    for n in raw_nodes:
        node_id = str(n["id"])
        x, y = positions[node_id]
        data = n.get("data") or {}
        node = Node(
            node_id=node_id,
            node_type=str(n.get("type", "")),
            name=str(data.get("name", "")),
            x=x,
            y=y,
            data=data,
        )
        nodes[node_id] = node

    edges: list[Edge] = []
    for edge in raw_edges:
        edges.append(
            Edge(
                source=str(edge["source"]),
                target=str(edge["target"]),
                source_handle=str(edge.get("sourceHandle", "")),
            )
        )
    return workflow_name, start_node, nodes, edges


def _edge_label(edge: Edge, nodes: dict[str, Node]) -> str:
    src = nodes.get(edge.source)
    if src is None:
        return "next"

    handle = edge.source_handle
    if handle == "loop_body":
        return "loop_body"
    if handle == "loop_next":
        return "loop_next"
    if handle.startswith("condition-"):
        idx = handle.split("-", maxsplit=1)[1]
        conditions = src.data.get("conditions") or {}
        expr = conditions.get(idx)
        if expr:
            return f"{handle}: {expr}"
        return handle
    if handle:
        return handle

    if src.node_type == "loop":
        expr = src.data.get("condition")
        if expr:
            return f"loop_exit: {expr}"
        return "loop_exit"
    return "next"


def _edge_sort_key(edge: Edge, nodes: dict[str, Node]) -> tuple[int, int, int, str]:
    tgt = nodes.get(edge.target)
    tx = tgt.x if tgt else 0
    ty = tgt.y if tgt else 0
    handle = edge.source_handle

    if handle == "loop_body":
        priority = 0
    elif handle.startswith("condition-"):
        try:
            priority = 1 + int(handle.split("-", maxsplit=1)[1])
        except ValueError:
            priority = 1
    elif handle == "loop_next":
        priority = 90
    elif handle:
        priority = 50
    else:
        src = nodes.get(edge.source)
        priority = 80 if src and src.node_type == "loop" else 60
    return (priority, tx, ty, edge.target)


def _render_lanes(nodes: dict[str, Node], edges: list[Edge]) -> list[str]:
    lines: list[str] = []
    by_y: dict[int, list[Node]] = {}
    for node in nodes.values():
        by_y.setdefault(node.y, []).append(node)

    edge_pairs = {(edge.source, edge.target) for edge in edges}
    for y in sorted(by_y):
        lane_nodes = sorted(by_y[y], key=lambda n: (n.x, n.node_id))
        buckets: list[list[Node]] = []
        for node in lane_nodes:
            if buckets and buckets[-1][0].x == node.x:
                buckets[-1].append(node)
            else:
                buckets.append([node])

        if not buckets:
            continue

        line = f"y={y:>4} | "
        first = True
        for idx, bucket in enumerate(buckets):
            token = " || ".join(_node_token(n) for n in bucket)
            if first:
                line += token
                first = False
            else:
                prev = buckets[idx - 1]
                sep = " --> " if _edge_exists(edge_pairs, prev, bucket) else "     "
                line += sep + token
        lines.append(line)
    return lines


def _render_flow_tree(start: str, nodes: dict[str, Node], edges: list[Edge]) -> list[str]:
    outgoing: dict[str, list[Edge]] = {}
    for edge in edges:
        outgoing.setdefault(edge.source, []).append(edge)
    for node_id in list(outgoing.keys()):
        outgoing[node_id] = sorted(
            outgoing[node_id],
            key=lambda edge: _edge_sort_key(edge, nodes),
        )

    rendered_once: set[str] = set()

    def walk(node_id: str, prefix: str, stack: tuple[str, ...]) -> list[str]:
        node = nodes.get(node_id)
        if node is None:
            return [f"{prefix}[{node_id}|UNKNOWN|?]"]

        lines = [f"{prefix}{_node_token(node)}"]
        children = outgoing.get(node_id, [])
        if not children:
            rendered_once.add(node_id)
            return lines

        rendered_once.add(node_id)
        for idx, edge in enumerate(children):
            is_last = idx == len(children) - 1
            connector = "└─" if is_last else "├─"
            child_prefix = prefix + ("   " if is_last else "│  ")
            label = _edge_label(edge, nodes)
            target = edge.target

            if target in stack:
                cyc = nodes.get(target)
                cyc_token = _node_token(cyc) if cyc else f"[{target}|UNKNOWN|?]"
                lines.append(f"{prefix}{connector} {label} -> {cyc_token} (cycle)")
                continue

            if target in rendered_once:
                seen = nodes.get(target)
                seen_token = _node_token(seen) if seen else f"[{target}|UNKNOWN|?]"
                lines.append(f"{prefix}{connector} {label} -> {seen_token} (already shown)")
                continue

            lines.append(f"{prefix}{connector} {label} ->")
            lines.extend(walk(target, child_prefix, stack + (node_id,)))

        return lines

    return walk(start, "", tuple())


def _render_workflow(path: Path) -> str:
    workflow_name, start_node, nodes, edges = _load_workflow(path)
    lines: list[str] = []
    lines.append(f"=== {path.name} ===")
    lines.append(f"name: {workflow_name}")
    lines.append(f"start_node: {start_node}")
    lines.append(f"nodes: {len(nodes)}  edges: {len(edges)}")
    lines.append("")
    lines.append("Frontend-like lane layout (x/y)")
    lines.append("--------------------------------")
    lines.extend(_render_lanes(nodes, edges))
    lines.append("")
    lines.append("Flow tree (branch/loop semantics)")
    lines.append("---------------------------------")
    lines.extend(_render_flow_tree(start_node, nodes, edges))
    return "\n".join(lines).rstrip() + "\n"


def _discover_workflows(root: Path, include_backups: bool) -> list[Path]:
    candidate_dirs = [
        root / "app" / "workflow_assets" / "templates",
        root / "backend" / "app" / "workflow_assets" / "templates",
    ]
    template_dir = next((path for path in candidate_dirs if path.is_dir()), None)
    if template_dir is None:
        raise SystemExit(
            "No workflow templates directory found. Checked: "
            + ", ".join(str(path) for path in candidate_dirs)
        )
    candidates = sorted(template_dir.glob("*.json*"))
    selected: list[Path] = []
    for path in candidates:
        name = path.name
        if name.endswith(".json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                print(
                    f"WARN: skipping invalid workflow JSON {path}: {exc}",
                    file=sys.stderr,
                )
                continue
            if isinstance(payload.get("nodes"), list) and isinstance(payload.get("edges"), list):
                selected.append(path)
            continue
        if include_backups and (".bak_" in name or ".broken_" in name):
            selected.append(path)
    return selected


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render workflow templates as ASCII diagrams.")
    parser.add_argument(
        "--workflow",
        action="append",
        default=[],
        help="Workflow JSON path (repeatable). Default: all templates/*.json (excluding backups).",
    )
    parser.add_argument(
        "--include-backups",
        action="store_true",
        help="Include *.bak_* / *.broken_* workflow files when auto-discovering.",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Optional output file. If omitted, print to stdout.",
    )
    return parser.parse_args()


def _resolve_repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _normalize_workflow_path(path_text: str, repo_root: Path) -> Path:
    normalized = path_text
    if not (repo_root / "backend").is_dir() and normalized.startswith("backend/"):
        normalized = normalized[len("backend/"):]
    path = Path(normalized)
    if path.is_absolute():
        return path
    return repo_root / path


def main() -> int:
    args = parse_args()
    repo_root = _resolve_repo_root()

    if args.workflow:
        workflows = [_normalize_workflow_path(p, repo_root) for p in args.workflow]
    else:
        workflows = _discover_workflows(repo_root, include_backups=args.include_backups)

    if not workflows:
        raise SystemExit("No workflow files found.")

    rendered_parts = [_render_workflow(path) for path in workflows]
    rendered = "\n".join(rendered_parts).rstrip() + "\n"

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
