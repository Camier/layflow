"""Minimal data-source inspection for scripts/headless.sh.

This workspace intentionally keeps this helper dependency-light.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    args = parser.parse_args(argv)

    from app.core.config import settings

    data_root = (settings.external_data_root or "").strip()
    datalab_root = (
        getattr(settings, "rag_evidence_blocks_datalab_root", "") or ""
    ).strip()

    out = {
        "external_data_root": data_root,
        "external_data_root_exists": bool(data_root and Path(data_root).exists()),
        "datalab_extraction_root": datalab_root,
        "datalab_extraction_root_exists": bool(
            datalab_root and Path(datalab_root).exists()
        ),
        "milvus_uri": getattr(settings, "milvus_uri", ""),
        "model_server_url": getattr(settings, "model_server_url", ""),
        "rag_vector_search_provider": getattr(
            settings, "rag_vector_search_provider", ""
        ),
        "rag_evidence_blocks_collection": getattr(
            settings, "rag_evidence_blocks_collection", ""
        ),
        "env": {
            "MILVUS_URI": os.getenv("MILVUS_URI", ""),
            "MODEL_SERVER_URL": os.getenv("MODEL_SERVER_URL", ""),
            "EXTERNAL_DATA_ROOT": os.getenv("EXTERNAL_DATA_ROOT", ""),
        },
    }

    if args.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        for k, v in out.items():
            if k == "env":
                continue
            print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
