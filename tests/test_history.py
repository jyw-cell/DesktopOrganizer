"""整理历史持久化和撤销测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.history import HistoryManager, HistoryRepository, UndoStatus
from core.organizer import ConflictPolicy, FileOrganizer
from core.rules import MatchType, OrganizingRule
from core.scanner import DesktopScanner


class HistoryTests(unittest.TestCase):
    def _move_file(
        self,
        root: Path,
        *,
        conflict_policy: ConflictPolicy = ConflictPolicy.AUTO_RENAME,
        existing_target_content: str | None = None,
    ):
        desktop = root / "Desktop"
        target = root / "Target"
        backup_root = root / "Backups"
        desktop.mkdir()
        target.mkdir()
        (desktop / "note.txt").write_text("new", encoding="utf-8")
        if existing_target_content is not None:
            (target / "note.txt").write_text(existing_target_content, encoding="utf-8")
        rule = OrganizingRule.create(
            name="文档",
            match_type=MatchType.EXTENSIONS,
            extensions="txt",
            target=str(target),
        )
        organizer = FileOrganizer(backup_root=backup_root)
        preview = organizer.build_preview(DesktopScanner(desktop).scan(), [rule])
        report = organizer.execute(preview, conflict_policy)
        return desktop, target, backup_root, report

    def test_execution_history_is_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop, _target, _backups, report = self._move_file(root)
            repository = HistoryRepository(root / "history.json")

            batch = repository.record_execution(report, desktop)
            loaded = repository.load()

            self.assertIsNotNone(batch)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].moves[0].source.name, "note.txt")
            self.assertEqual(loaded[0].moves[0].destination.name, "note.txt")
            self.assertFalse(loaded[0].is_undone)

    def test_undo_restores_file_to_desktop(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop, target, backups, report = self._move_file(root)
            repository = HistoryRepository(root / "history.json")
            repository.record_execution(report, desktop)
            manager = HistoryManager(repository, backup_root=backups)

            undo_report = manager.undo_latest()

            self.assertEqual(undo_report.restored_count, 1)
            self.assertTrue(undo_report.batch_complete)
            self.assertEqual((desktop / "note.txt").read_text(encoding="utf-8"), "new")
            self.assertFalse((target / "note.txt").exists())
            self.assertTrue(repository.load()[0].is_undone)

    def test_undo_auto_renames_when_desktop_name_is_occupied(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop, _target, backups, report = self._move_file(root)
            (desktop / "note.txt").write_text("new desktop item", encoding="utf-8")
            repository = HistoryRepository(root / "history.json")
            repository.record_execution(report, desktop)

            undo_report = HistoryManager(repository, backup_root=backups).undo_latest()

            restored = undo_report.results[0].restored_path
            self.assertEqual(restored.name, "note(1).txt")
            self.assertEqual((desktop / "note.txt").read_text(encoding="utf-8"), "new desktop item")
            self.assertEqual(restored.read_text(encoding="utf-8"), "new")

    def test_undo_overwrite_restores_original_target_from_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop, target, backups, report = self._move_file(
                root,
                conflict_policy=ConflictPolicy.OVERWRITE,
                existing_target_content="old",
            )
            repository = HistoryRepository(root / "history.json")
            batch = repository.record_execution(report, desktop)
            self.assertTrue(batch.moves[0].backup_path.exists())

            undo_report = HistoryManager(repository, backup_root=backups).undo_latest()

            self.assertEqual(undo_report.restored_count, 1)
            self.assertEqual((desktop / "note.txt").read_text(encoding="utf-8"), "new")
            self.assertEqual((target / "note.txt").read_text(encoding="utf-8"), "old")
            saved_move = repository.load()[0].moves[0]
            self.assertTrue(saved_move.backup_restored)
            self.assertTrue(saved_move.is_complete)

    def test_missing_moved_file_keeps_batch_undoable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop, target, backups, report = self._move_file(root)
            moved_elsewhere = root / "moved_elsewhere.txt"
            (target / "note.txt").rename(moved_elsewhere)
            repository = HistoryRepository(root / "history.json")
            repository.record_execution(report, desktop)

            undo_report = HistoryManager(repository, backup_root=backups).undo_latest()

            self.assertEqual(undo_report.failed_count, 1)
            self.assertEqual(undo_report.results[0].status, UndoStatus.FAILED)
            self.assertFalse(undo_report.batch_complete)
            self.assertEqual(repository.load()[0].undoable_count, 1)
            self.assertTrue(moved_elsewhere.exists())

    def test_replaced_destination_is_not_moved_by_undo(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop, target, backups, report = self._move_file(root)
            repository = HistoryRepository(root / "history.json")
            repository.record_execution(report, desktop)
            original_moved_item = root / "original_moved_item.txt"
            (target / "note.txt").rename(original_moved_item)
            (target / "note.txt").write_text("replacement", encoding="utf-8")

            undo_report = HistoryManager(repository, backup_root=backups).undo_latest()

            self.assertEqual(undo_report.failed_count, 1)
            self.assertIn("替换", undo_report.results[0].message)
            self.assertEqual((target / "note.txt").read_text(encoding="utf-8"), "replacement")
            self.assertTrue(original_moved_item.exists())
            self.assertFalse((desktop / "note.txt").exists())


if __name__ == "__main__":
    unittest.main()
