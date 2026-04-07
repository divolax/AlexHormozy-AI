from __future__ import annotations

import argparse

from src.advisor_core import MODE_CONFIG
from src.mixed_trial import (
    DEFAULT_ACTIVE_COLLECTION,
    DEFAULT_BASELINE_CHUNKS,
    DEFAULT_BENCHMARK_PATH,
    DEFAULT_EVAL_OUTPUT,
    DEFAULT_MERGED_CHUNKS,
    DEFAULT_MIXED_COLLECTION,
    evaluate_collections,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate baseline vs mixed Chroma collections on a fixed question set.")
    parser.add_argument("--benchmark", default=DEFAULT_BENCHMARK_PATH, help="Benchmark questions file (.jsonl, .json, or .txt).")
    parser.add_argument("--baseline-collection", default=DEFAULT_ACTIVE_COLLECTION, help="Baseline collection name.")
    parser.add_argument("--baseline-chunks", default=DEFAULT_BASELINE_CHUNKS, help="Baseline chunks JSONL path.")
    parser.add_argument("--mixed-collection", default=DEFAULT_MIXED_COLLECTION, help="Mixed trial collection name.")
    parser.add_argument("--mixed-chunks", default=DEFAULT_MERGED_CHUNKS, help="Mixed trial chunks JSONL path.")
    parser.add_argument("--persist-dir", default=".chroma", help="Chroma persist directory.")
    parser.add_argument("--mode", choices=sorted(MODE_CONFIG.keys()), default="standard", help="Ask mode for both collections.")
    parser.add_argument("--output", default=DEFAULT_EVAL_OUTPUT, help="Evaluation report JSON path.")
    parser.add_argument(
        "--promotion-threshold-pp",
        type=float,
        default=10.0,
        help="Minimum manual acceptable-answer delta required for promotion.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = evaluate_collections(
        benchmark_path=args.benchmark,
        baseline_collection=args.baseline_collection,
        baseline_chunks=args.baseline_chunks,
        mixed_collection=args.mixed_collection,
        mixed_chunks=args.mixed_chunks,
        persist_dir=args.persist_dir,
        mode=args.mode,
        output=args.output,
        promotion_threshold_pp=args.promotion_threshold_pp,
    )
    print(f"Evaluation report: {result['output']}")
    print(f"Questions evaluated: {result['questions']}")
    print(f"Promotion gate: {result['summary']['promotion_gate']['status']}")
    print(f"Promotion reason: {result['summary']['promotion_gate']['reason']}")


if __name__ == "__main__":
    main()
