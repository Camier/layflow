import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class CheckpointMetadata:
    checkpoint_id: str
    seq: int
    fingerprint: str
    trigger: str
    created_at: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compute_workflow_fingerprint(
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    start_node: str,
) -> str:
    canonical_payload = {
        "start_node": start_node,
        "nodes": sorted(nodes, key=_node_sort_key),
        "edges": sorted(edges, key=_edge_sort_key),
    }
    canonical_json = json.dumps(
        canonical_payload, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


def _node_sort_key(node: Dict[str, Any]) -> str:
    return str(node.get("id", ""))


def _edge_sort_key(edge: Dict[str, Any]) -> str:
    return f"{edge.get('source', '')}->{edge.get('target', '')}"
