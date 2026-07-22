"""整理预览、冲突策略和安全移动测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.organizer import (
    ConflictPolicy,
    FileOrganizer,
    MovePlan,
    MoveStatus,
    OrganizationPreview,
    PlanStatus,
)
from core.rules import MatchType, OrganizingRule
from core.scanner import DesktopScanner


class FileOrganizerTests(unittest.TestCase):
    def _rule(self, target: Path, extensions: str = "txt") -> OrganizingRule:
        return OrganizingRule.create(
            name="测试规则",
            match_type=MatchType.EXTENSIONS,
            extensions=extensions,
            target=str(target),
        )

    def test_preview_matches_rules_and_reports_unmatched_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            target = root / "Target"
            desktop.mkdir()
            target.mkdir()
            (desktop / "note.txt").write_text("text", encoding="utf-8")
            (desktop / "photo.jpg").write_bytes(b"image")

            scan = DesktopScanner(desktop).scan()
            preview = FileOrganizer(backup_root=root / "Backups").build_preview(
                scan, [self._rule(target)]
            )

            self.assertEqual(len(preview.plans), 1)
            self.assertEqual(preview.plans[0].source.name, "note.txt")
            self.assertEqual(preview.plans[0].status, PlanStatus.READY)
            self.assertEqual(preview.unmatched_count, 1)
            self.assertEqual(preview.executable_count(ConflictPolicy.AUTO_RENAME), 1)

    def test_auto_rename_preserves_existing_destination(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            target = root / "Target"
            desktop.mkdir()
            target.mkdir()
            (desktop / "note.txt").write_text("new", encoding="utf-8")
            (target / "note.txt").write_text("old", encoding="utf-8")

            organizer = FileOrganizer(backup_root=root / "Backups")
            preview = organizer.build_preview(
                DesktopScanner(desktop).scan(), [self._rule(target)]
            )
            self.assertTrue(preview.plans[0].conflict_at_preview)

            report = organizer.execute(preview, ConflictPolicy.AUTO_RENAME)

            self.assertEqual(report.moved_count, 1)
            self.assertFalse((desktop / "note.txt").exists())
            self.assertEqual((target / "note.txt").read_text(encoding="utf-8"), "old")
            self.assertEqual((target / "note(1).txt").read_text(encoding="utf-8"), "new")

    def test_skip_conflict_leaves_source_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            target = root / "Target"
            desktop.mkdir()
            target.mkdir()
            source = desktop / "note.txt"
            source.write_text("new", encoding="utf-8")
            (target / "note.txt").write_text("old", encoding="utf-8")

            organizer = FileOrganizer(backup_root=root / "Backups")
            preview = organizer.build_preview(
                DesktopScanner(desktop).scan(), [self._rule(target)]
            )
            report = organizer.execute(preview, ConflictPolicy.SKIP)

            self.assertEqual(report.skipped_count, 1)
            self.assertTrue(source.exists())
            self.assertEqual(report.results[0].status, MoveStatus.SKIPPED)

    def test_overwrite_moves_old_destination_to_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            target = root / "Target"
            backup_root = root / "Backups"
            desktop.mkdir()
            target.mkdir()
            (desktop / "note.txt").write_text("new", encoding="utf-8")
            (target / "note.txt").write_text("old", encoding="utf-8")

            organizer = FileOrganizer(backup_root=backup_root)
            preview = organizer.build_preview(
                DesktopScanner(desktop).scan(), [self._rule(target)]
            )
            report = organizer.execute(preview, ConflictPolicy.OVERWRITE)

            result = report.results[0]
            self.assertEqual(result.status, MoveStatus.MOVED)
            self.assertEqual((target / "note.txt").read_text(encoding="utf-8"), "new")
            self.assertIsNotNone(result.backup_path)
            self.assertEqual(result.backup_path.read_text(encoding="utf-8"), "old")

    def test_missing_and_same_targets_are_not_executed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            desktop.mkdir()
            (desktop / "note.txt").write_text("text", encoding="utf-8")
            scan = DesktopScanner(desktop).scan()
            organizer = FileOrganizer(backup_root=root / "Backups")

            missing_preview = organizer.build_preview(
                scan, [self._rule(root / "Missing")]
            )
            self.assertEqual(missing_preview.plans[0].status, PlanStatus.TARGET_MISSING)
            missing_report = organizer.execute(
                missing_preview, ConflictPolicy.AUTO_RENAME
            )
            self.assertEqual(missing_report.skipped_count, 1)

            same_preview = organizer.build_preview(scan, [self._rule(desktop)])
            self.assertEqual(same_preview.plans[0].status, PlanStatus.SAME_LOCATION)
            self.assertEqual(same_preview.executable_count(ConflictPolicy.AUTO_RENAME), 0)
            self.assertTrue((desktop / "note.txt").exists())

    def test_folder_cannot_be_moved_inside_itself(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            source_folder = desktop / "课程资料"
            nested_target = source_folder / "已整理"
            nested_target.mkdir(parents=True)
            rule = OrganizingRule.create(
                name="课程文件夹",
                match_type=MatchType.FOLDER_NAME,
                folder_contains="课程",
                target=str(nested_target),
            )

            preview = FileOrganizer(backup_root=root / "Backups").build_preview(
                DesktopScanner(desktop).scan(), [rule]
            )
            self.assertEqual(preview.plans[0].status, PlanStatus.TARGET_INSIDE_SOURCE)
            self.assertEqual(preview.executable_count(ConflictPolicy.AUTO_RENAME), 0)

    def test_rule_target_folder_is_protected_from_folder_rules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            target = desktop / "已整理"
            target.mkdir(parents=True)
            rule = OrganizingRule.create(
                name="整理文件夹",
                match_type=MatchType.FOLDER_NAME,
                folder_contains="整理",
                target=str(target),
            )

            preview = FileOrganizer(backup_root=root / "Backups").build_preview(
                DesktopScanner(desktop).scan(), [rule]
            )
            self.assertEqual(preview.plans, ())
            self.assertEqual(preview.protected_target_count, 1)

    def test_execute_rejects_source_outside_desktop(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            desktop = root / "Desktop"
            target = root / "Target"
            desktop.mkdir()
            target.mkdir()
            outside = root / "outside.txt"
            outside.write_text("keep", encoding="utf-8")
            plan = MovePlan(
                source=outside,
                target_directory=target,
                desired_destination=target / outside.name,
                rule_id="test",
                rule_name="测试规则",
                is_directory=False,
                status=PlanStatus.READY,
                conflict_at_preview=False,
            )
            preview = OrganizationPreview(
                desktop_path=desktop,
                plans=(plan,),
                unmatched_count=0,
                protected_target_count=0,
            )

            report = FileOrganizer(backup_root=root / "Backups").execute(
                preview, ConflictPolicy.AUTO_RENAME
            )
            self.assertEqual(report.failed_count, 1)
            self.assertTrue(outside.exists())
            self.assertFalse((target / outside.name).exists())


if __name__ == "__main__":
    unittest.main()
