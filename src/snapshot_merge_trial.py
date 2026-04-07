from __future__ import annotations

import argparse

from src.mixed_trial import (
    DEFAULT_ACTIVE_COLLECTION,
    DEFAULT_BASELINE_CHUNKS,
    DEFAULT_FREE_INPUT,
    DEFAULT_MIXED_COLLECTION,
    DEFAULT_PAID_INPUT,
    DEFAULT_SNAPSHOT_ROOT,
    snapshot_trial,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a safe snapshot before building a mixed transcript trial.")
    parser.add_argument("--paid-input", default=DEFAULT_PAID_INPUT, help="Paid transcripts JSONL.")
    parser.add_argument("--free-input", default=DEFAULT_FREE_INPUT, help="Free transcripts JSONL.")
    parser.add_argument("--chunks-input", default=DEFAULT_BASELINE_CHUNKS, help="Baseline chunks JSONL.")
    parser.add_argument("--snapshot-root", default=DEFAULT_SNAPSHOT_ROOT, help="Root directory for trial snapshots.")
    parser.add_argument("--persist-dir", default=".chroma", help="Chroma persist directory.")
    parser.add_argument("--active-collection", default=DEFAULT_ACTIVE_COLLECTION, help="Current bot collection to snapshot.")
    parser.add_argument("--baseline-collection", default="", help="Optional explicit name for the cloned baseline collection.")
    parser.add_argument("--mixed-collection", default=DEFAULT_MIXED_COLLECTION, help="Planned mixed trial collection name.")
    parser.add_argument("--batch-size", type=int, default=128, help="Batch size for collection cloning.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = snapshot_trial(
        paid_input=args.paid_input,
        free_input=args.free_input,
        chunks_input=args.chunks_input,
        snapshot_root=args.snapshot_root,
        persist_dir=args.persist_dir,
        active_collection=args.active_collection,
        baseline_collection=args.baseline_collection,
        mixed_collection=args.mixed_collection,
        batch_size=args.batch_size,
    )
    print(f"Snapshot dir: {result['snapshot_dir']}")
    print(f"Manifest: {result['manifest_path']}")
    print(f"Baseline snapshot collection: {result['baseline_snapshot_collection']}")
    print(f"Paid rows: {result['stats']['paid']['rows']}, Free rows: {result['stats']['free']['rows']}")
    print(f"Overlap video ids: {result['stats']['overlap_video_ids']}")


if __name__ == "__main__":
    main()
