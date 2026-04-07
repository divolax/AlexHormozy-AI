from __future__ import annotations

import argparse

from src.mixed_trial import (
    CANONICAL_POLICY_FREE_FIRST,
    DEFAULT_FREE_INPUT,
    DEFAULT_MERGED_OUTPUT,
    DEFAULT_PAID_INPUT,
    merge_trial_corpora,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a merged transcript corpus without mutating paid/free sources.")
    parser.add_argument("--paid-input", default=DEFAULT_PAID_INPUT, help="Paid transcripts JSONL.")
    parser.add_argument("--free-input", default=DEFAULT_FREE_INPUT, help="Free transcripts JSONL.")
    parser.add_argument("--output", default=DEFAULT_MERGED_OUTPUT, help="Merged transcripts JSONL.")
    parser.add_argument(
        "--canonical-policy",
        choices=[CANONICAL_POLICY_FREE_FIRST],
        default=CANONICAL_POLICY_FREE_FIRST,
        help="Canonical row selection policy for overlapping video_ids.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = merge_trial_corpora(
        paid_input=args.paid_input,
        free_input=args.free_input,
        output=args.output,
        policy=args.canonical_policy,
    )
    print(f"Merged output: {result['output']}")
    print(f"Policy: {result['policy']}")
    print(
        "Rows: {rows}, ok: {ok}, missing: {missing}, failed: {failed}".format(
            rows=result["stats"]["rows"],
            ok=result["stats"]["ok"],
            missing=result["stats"]["missing"],
            failed=result["stats"]["failed"],
        )
    )
    print(f"Corpus sources: {result['corpus_source_counts']}")
    print(f"Overlap rows: {result['overlap_rows']}")


if __name__ == "__main__":
    main()
