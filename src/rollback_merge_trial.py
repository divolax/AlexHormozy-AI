from __future__ import annotations

import argparse

from src.mixed_trial import rollback_trial


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Restore a mixed-trial workspace from a snapshot manifest.")
    parser.add_argument("--manifest", required=True, help="Snapshot manifest JSON path.")
    parser.add_argument("--batch-size", type=int, default=128, help="Batch size for collection cloning.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = rollback_trial(manifest_path=args.manifest, batch_size=args.batch_size)
    print(f"Rolled back from manifest: {result['manifest_path']}")
    for item in result["restored_files"]:
        print(f"Restored file: {item['target']} <- {item['restored_from']}")
    if result["pre_restore_collection_backup"]:
        backup = result["pre_restore_collection_backup"]
        print(
            "Pre-restore collection backup: {target_collection} ({target_count} chunks)".format(
                **backup,
            )
        )
    print(
        "Restored collection: {target_collection} ({target_count} chunks)".format(
            **result["collection_restore"],
        )
    )


if __name__ == "__main__":
    main()
