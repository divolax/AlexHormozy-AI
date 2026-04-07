from __future__ import annotations

import argparse
from pathlib import Path

from src.common import list_backups, restore_backup


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Restore a JSONL file from automatic backups.")
    parser.add_argument("--target", required=True, help="Target JSONL path to restore.")
    parser.add_argument("--backup", default="", help="Optional explicit backup file path.")
    parser.add_argument("--list", action="store_true", help="List available backups for the target and exit.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    target = Path(args.target)

    if args.list:
        backups = list_backups(target)
        if not backups:
            print(f"No backups found for: {target}")
            return
        print(f"Available backups for: {target}")
        for backup in backups:
            print(str(backup))
        return

    restored_from = restore_backup(target, args.backup or None)
    print(f"Restored {target} from {restored_from}")


if __name__ == "__main__":
    main()
