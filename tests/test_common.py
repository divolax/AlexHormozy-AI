from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.common import list_backups, read_jsonl, restore_backup, write_jsonl


class JsonlBackupTests(unittest.TestCase):
    def test_write_jsonl_creates_backup_before_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir_raw:
            temp_dir = Path(temp_dir_raw)
            target = temp_dir / "data" / "records.jsonl"

            write_jsonl(target, [{"video_id": "a", "status": "ok"}], backup=True)
            self.assertEqual(read_jsonl(target), [{"video_id": "a", "status": "ok"}])
            self.assertEqual(list_backups(target), [])

            write_jsonl(target, [{"video_id": "b", "status": "failed"}], backup=True)

            backups = list_backups(target)
            self.assertEqual(len(backups), 1)
            self.assertEqual(read_jsonl(backups[0]), [{"video_id": "a", "status": "ok"}])
            self.assertEqual(read_jsonl(target), [{"video_id": "b", "status": "failed"}])

    def test_restore_backup_restores_previous_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir_raw:
            temp_dir = Path(temp_dir_raw)
            target = temp_dir / "data" / "records.jsonl"

            write_jsonl(target, [{"video_id": "a", "status": "ok"}], backup=True)
            write_jsonl(target, [{"video_id": "b", "status": "failed"}], backup=True)

            restored_from = restore_backup(target)

            self.assertTrue(restored_from.exists())
            self.assertEqual(read_jsonl(target), [{"video_id": "a", "status": "ok"}])
            self.assertGreaterEqual(len(list_backups(target)), 2)


if __name__ == "__main__":
    unittest.main()
