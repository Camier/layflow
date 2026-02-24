"""Download ColQwen2.5 model weights locally for headless runs.

This is intentionally not invoked automatically: downloading multi-GB weights is an explicit action.

Usage:
  python scripts/download_colqwen2_5.py --repo vidore/colqwen2.5-v0.2 --dest model_weights/colqwen2.5-v0.2

For reproducibility, you can also pass --revision <git-commit-sha>.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Download a ColQwen2.5 checkpoint from Hugging Face.")
    parser.add_argument(
        "--repo",
        default="vidore/colqwen2.5-v0.2",
        help="Hugging Face repo id (default: vidore/colqwen2.5-v0.2).",
    )
    parser.add_argument(
        "--dest",
        default="model_weights/colqwen2.5-v0.2",
        help="Destination directory for the snapshot download.",
    )
    parser.add_argument(
        "--revision",
        default="",
        help="Optional git commit hash / tag to pin a specific revision for reproducibility.",
    )
    args = parser.parse_args()

    # Import locally to keep this script importable even if huggingface_hub isn't installed yet.
    from huggingface_hub import snapshot_download

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)

    revision = args.revision.strip() or None
    snapshot_path = snapshot_download(
        repo_id=args.repo,
        revision=revision,
        local_dir=str(dest),
        local_dir_use_symlinks=False,
    )

    print(snapshot_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

