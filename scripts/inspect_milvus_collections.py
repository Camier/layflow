#!/usr/bin/env python3
"""
Inspect and compare Milvus collections (schema, indexes, row counts).

Usage:
  .venv/bin/python scripts/inspect_milvus_collections.py \
    --collection colpali_kanna_128 \
    --collection colpali_kanna_128_el
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, List, Optional, Tuple


def _type_to_str(t: Any) -> str:
    # Milvus may return either ints or DataType enums depending on client/version.
    try:
        return t.name  # type: ignore[attr-defined]
    except Exception:
        return str(t)


def _summarize_collection(client: Any, name: str) -> Dict[str, Any]:
    desc = client.describe_collection(name)
    stats = client.get_collection_stats(name)

    indexes: List[Dict[str, Any]] = []
    for index_name in client.list_indexes(name):
        try:
            indexes.append(client.describe_index(name, index_name=index_name))
        except TypeError:
            # Some pymilvus versions expect positional args.
            indexes.append(client.describe_index(name, index_name))

    fields: List[Dict[str, Any]] = []
    for f in desc.get("fields", []):
        fields.append(
            {
                "name": f.get("name"),
                "type": _type_to_str(f.get("type")),
                "params": f.get("params", {}),
                "is_primary": bool(f.get("is_primary", False)),
                "auto_id": bool(f.get("auto_id", False)),
            }
        )

    return {
        "collection_name": desc.get("collection_name", name),
        "aliases": desc.get("aliases", []),
        "row_count": stats.get("row_count"),
        "consistency_level": desc.get("consistency_level"),
        "enable_dynamic_field": desc.get("enable_dynamic_field"),
        "num_partitions": desc.get("num_partitions"),
        "fields": fields,
        "indexes": indexes,
    }


def _field_signature(fields: List[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    out: List[Tuple[str, str, str]] = []
    for f in fields:
        params = f.get("params") or {}
        params_str = json.dumps(params, sort_keys=True)
        out.append((str(f.get("name")), str(f.get("type")), params_str))
    return sorted(out)


def _compare(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    a_fields = _field_signature(a["fields"])
    b_fields = _field_signature(b["fields"])

    a_set = set(a_fields)
    b_set = set(b_fields)

    return {
        "row_count_delta": (a.get("row_count") or 0) - (b.get("row_count") or 0),
        "fields_only_in_a": sorted(a_set - b_set),
        "fields_only_in_b": sorted(b_set - a_set),
        "fields_in_both": sorted(a_set & b_set),
        # Index comparison is intentionally shallow: index param dicts can include per-build stats.
        "index_names_a": sorted({idx.get("index_name") for idx in a.get("indexes", [])}),
        "index_names_b": sorted({idx.get("index_name") for idx in b.get("indexes", [])}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Milvus collections (schema/index/stats).")
    parser.add_argument(
        "--uri",
        default=os.getenv("MILVUS_URI", "http://127.0.0.1:19530"),
        help="Milvus HTTP URI (default: $MILVUS_URI or http://127.0.0.1:19530)",
    )
    parser.add_argument(
        "--collection",
        action="append",
        dest="collections",
        default=[],
        help="Collection name to inspect (repeatable). If omitted, list + inspect defaults.",
    )
    parser.add_argument(
        "--format",
        choices=["json", "pretty"],
        default="pretty",
        help="Output format (default: pretty).",
    )
    args = parser.parse_args()

    # Import locally so the script fails fast with a useful error if deps are missing.
    from pymilvus import MilvusClient  # type: ignore

    client = MilvusClient(uri=args.uri)

    collections = args.collections or [
        "colpali_kanna_128",
        "colpali_kanna_128_el",
        "colpali_kanna_128_pages_sparse",
    ]

    summaries: Dict[str, Dict[str, Any]] = {}
    for name in collections:
        summaries[name] = _summarize_collection(client, name)

    compare: Optional[Dict[str, Any]] = None
    if len(collections) == 2:
        compare = _compare(summaries[collections[0]], summaries[collections[1]])

    payload = {"uri": args.uri, "collections": collections, "summaries": summaries, "compare": compare}

    if args.format == "json":
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    print(f"Milvus URI: {args.uri}")
    for name in collections:
        s = summaries[name]
        print(f"\n== {name}")
        print(f"row_count: {s.get('row_count')}")
        if s.get("aliases"):
            print(f"aliases: {s.get('aliases')}")
        print("fields:")
        for f in s["fields"]:
            params = f.get("params") or {}
            params_str = f" params={params}" if params else ""
            primary = " primary" if f.get("is_primary") else ""
            auto_id = " auto_id" if f.get("auto_id") else ""
            print(f"- {f.get('name')}: {f.get('type')}{params_str}{primary}{auto_id}")
        print("indexes:")
        for idx in s.get("indexes", []):
            field = idx.get("field_name")
            index_name = idx.get("index_name")
            index_type = idx.get("index_type")
            metric_type = idx.get("metric_type")
            extras = {k: v for k, v in idx.items() if k not in {"field_name", "index_name", "index_type", "metric_type"}}
            print(f"- {index_name}: {index_type} field={field} metric={metric_type} extras={extras}")

    if compare is not None:
        print("\n== Compare")
        print(f"row_count_delta (a-b): {compare['row_count_delta']}")
        print(f"index_names_a: {compare['index_names_a']}")
        print(f"index_names_b: {compare['index_names_b']}")
        if compare["fields_only_in_a"]:
            print("fields_only_in_a:")
            for item in compare["fields_only_in_a"]:
                print(f"- {item}")
        if compare["fields_only_in_b"]:
            print("fields_only_in_b:")
            for item in compare["fields_only_in_b"]:
                print(f"- {item}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

