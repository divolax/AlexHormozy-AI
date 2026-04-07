from __future__ import annotations

import argparse
import sys

from src.advisor_core import HormoziAdvisor, MODE_CONFIG, render_sources_text


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ask questions against Hormozi RAG index.")
    parser.add_argument("--question", required=True, help="User question.")
    parser.add_argument("--collection", default="hormozi", help="Chroma collection name.")
    parser.add_argument("--persist-dir", default=".chroma", help="Chroma persist directory.")
    parser.add_argument(
        "--mode",
        choices=sorted(MODE_CONFIG.keys()),
        default="standard",
        help="Cost/detail tradeoff profile.",
    )
    parser.add_argument("--top-k", type=int, default=0, help="Override retrieved chunk count.")
    parser.add_argument(
        "--max-chars-per-chunk",
        type=int,
        default=0,
        help="Override max characters sent from each retrieved chunk.",
    )
    parser.add_argument(
        "--max-distance",
        type=float,
        default=1.25,
        help="Distance threshold for low-confidence detection.",
    )
    return parser.parse_args()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = parse_args()
    advisor = HormoziAdvisor(
        collection_name=args.collection,
        persist_dir=args.persist_dir,
        max_distance=args.max_distance,
    )
    result = advisor.ask(
        question=args.question,
        mode_name=args.mode,
        top_k=args.top_k,
        max_chars_per_chunk=args.max_chars_per_chunk,
    )

    print("\n=== Answer ===\n")
    print(result.answer)
    if result.needs_clarification:
        print("\n=== Status ===\n")
        print("Waiting for one clarifying detail before retrieval.")
        return

    print("\n=== Sources ===\n")
    for source in render_sources_text(result.sources):
        print(source)


if __name__ == "__main__":
    main()
