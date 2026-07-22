"""桌面扫描核心模块测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.scanner import DesktopScanner, classify_path, format_file_size


class DesktopScannerTests(unittest.TestCase):
    def test_scan_returns_metadata_and_applies_safety_filters(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            desktop = Path(temp_dir)
            (desktop / "photo.JPG").write_bytes(b"image-data")
            (desktop / "notes.txt").write_text("hello", encoding="utf-8")
            (desktop / "unknown.xyz").write_bytes(b"x")
            (desktop / "课程资料").mkdir()
            (desktop / "system shortcut.lnk").write_bytes(b"shortcut")
            protected = desktop / "DesktopOrganizer.exe"
            protected.write_bytes(b"application")

            result = DesktopScanner(
                desktop_path=desktop,
                excluded_paths=(protected,),
            ).scan()

            items = {item.name: item for item in result.items}
            self.assertEqual(
                set(items),
                {"photo.JPG", "notes.txt", "unknown.xyz", "课程资料"},
            )
            self.assertEqual(items["photo.JPG"].category, "图片")
            self.assertEqual(items["notes.txt"].category, "文档")
            self.assertEqual(items["unknown.xyz"].category, "XYZ 文件")
            self.assertEqual(items["课程资料"].category, "文件夹")
            self.assertIsNone(items["课程资料"].size_bytes)
            self.assertEqual(items["notes.txt"].size_bytes, 5)
            self.assertEqual(result.skipped_shortcuts, 1)
            self.assertEqual(result.skipped_protected_items, 1)
            self.assertEqual(result.issues, ())

    def test_classification_is_case_insensitive(self) -> None:
        self.assertEqual(classify_path(Path("track.FLAC"), False), "音乐")
        self.assertEqual(classify_path(Path("installer.MSI"), False), "安装程序")
        self.assertEqual(classify_path(Path("archive.RAR"), False), "压缩包")

    def test_file_size_formatting(self) -> None:
        self.assertEqual(format_file_size(0), "0 B")
        self.assertEqual(format_file_size(1024), "1.0 KB")
        self.assertEqual(format_file_size(3 * 1024 * 1024 + 200_000), "3.2 MB")
        with self.assertRaises(ValueError):
            format_file_size(-1)


if __name__ == "__main__":
    unittest.main()
