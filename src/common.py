from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import json
import os
import shutil
import tempfile


def ensure_parent_dir(path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    file_path = Path(path)
    if not file_path.exists():
        return []

    items: list[dict[str, Any]] = []
    with file_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            items.append(json.loads(line))
    return items


def get_backup_dir(path: str | Path) -> Path:
    file_path = Path(path)
    return file_path.parent / "_backups" / file_path.name


def list_backups(path: str | Path) -> list[Path]:
    backup_dir = get_backup_dir(path)
    if not backup_dir.exists():
        return []
    return sorted((item for item in backup_dir.iterdir() if item.is_file()), key=lambda item: item.name, reverse=True)


def create_backup(path: str | Path, keep: int = 20) -> Path | None:
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        return None

    backup_dir = get_backup_dir(file_path)
    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%fZ")
    backup_path = backup_dir / f"{timestamp}-{file_path.name}"
    shutil.copy2(file_path, backup_path)

    backups = list_backups(file_path)
    for stale_backup in backups[keep:]:
        stale_backup.unlink(missing_ok=True)

    return backup_path


def write_text_atomic(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    file_path = Path(path)
    ensure_parent_dir(file_path)

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding=encoding, dir=file_path.parent, delete=False) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
            temp_path = Path(handle.name)

        os.replace(temp_path, file_path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)


def restore_backup(target_path: str | Path, backup_path: str | Path | None = None, keep: int = 20) -> Path:
    file_path = Path(target_path)
    backups = list_backups(file_path)
    selected_backup = Path(backup_path) if backup_path else (backups[0] if backups else None)
    if selected_backup is None or not selected_backup.exists():
        raise FileNotFoundError(f"No backup available for {file_path}")

    if file_path.exists():
        create_backup(file_path, keep=keep)

    ensure_parent_dir(file_path)
    shutil.copy2(selected_backup, file_path)
    return selected_backup


def write_jsonl(path: str | Path, rows: list[dict[str, Any]], *, backup: bool = True, keep_backups: int = 20) -> None:
    file_path = Path(path)
    payload_lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    payload = "\n".join(payload_lines)
    if payload:
        payload += "\n"

    if backup and file_path.exists():
        create_backup(file_path, keep=keep_backups)

    write_text_atomic(file_path, payload)
