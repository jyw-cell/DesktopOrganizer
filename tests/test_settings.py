"""运行时路径、设置持久化和右键菜单命令测试。"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from core.context_menu import build_launch_command
from core.organizer import ConflictPolicy
from core.paths import AppPaths
from core.settings import AppSettings, SettingsRepository, is_auto_run_due


class SettingsTests(unittest.TestCase):
    def test_settings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "settings.json"
            repository = SettingsRepository(path)
            settings = AppSettings(
                conflict_policy=ConflictPolicy.SKIP,
                auto_organize_enabled=True,
                auto_organize_time="21:45",
                minimize_to_tray=False,
                last_auto_run_date="2026-07-20",
            )
            repository.save(settings)
            self.assertEqual(repository.load(), settings)

    def test_invalid_auto_time_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            AppSettings(auto_organize_time="25:99")

    def test_auto_run_is_due_after_scheduled_time_once_per_day(self) -> None:
        settings = AppSettings(
            auto_organize_enabled=True,
            auto_organize_time="22:00",
        )
        self.assertFalse(is_auto_run_due(settings, datetime(2026, 7, 22, 21, 59)))
        self.assertTrue(is_auto_run_due(settings, datetime(2026, 7, 22, 22, 0)))
        self.assertTrue(is_auto_run_due(settings, datetime(2026, 7, 22, 23, 30)))

        completed = AppSettings(
            auto_organize_enabled=True,
            auto_organize_time="22:00",
            last_auto_run_date="2026-07-22",
        )
        self.assertFalse(is_auto_run_due(completed, datetime(2026, 7, 22, 23, 30)))

    def test_disabled_auto_run_is_never_due(self) -> None:
        settings = AppSettings(
            auto_organize_enabled=False,
            auto_organize_time="00:00",
        )
        self.assertFalse(is_auto_run_due(settings, datetime(2026, 7, 22, 23, 59)))

    def test_app_paths_copy_seed_files_once(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp_dir:
            paths = AppPaths.create(
                resource_root=project_root,
                data_root=Path(temp_dir) / "UserData",
            )
            paths.initialize()
            self.assertTrue(paths.rules_path.is_file())
            self.assertTrue(paths.history_path.is_file())
            self.assertTrue(paths.settings_path.is_file())

            paths.rules_path.write_text("custom", encoding="utf-8")
            paths.initialize()
            self.assertEqual(paths.rules_path.read_text(encoding="utf-8"), "custom")

    def test_source_context_menu_command_is_quoted_and_actionable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "Project With Spaces"
            command = build_launch_command(root)
            self.assertIn("main.py", command)
            self.assertIn("--organize-now", command)
            self.assertIn('"', command)


if __name__ == "__main__":
    unittest.main()
