"""规则模型、匹配和 JSON 持久化测试。"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from core.rules import (
    MatchType,
    OrganizingRule,
    RuleRepository,
    RuleValidationError,
    normalize_extensions,
    normalize_keywords,
)
from core.scanner import DesktopItem


def make_item(
    root: Path,
    name: str,
    category: str,
    extension: str,
    is_directory: bool = False,
) -> DesktopItem:
    return DesktopItem(
        name=name,
        category=category,
        extension=extension,
        size_bytes=None if is_directory else 100,
        modified_at=datetime(2026, 7, 21, 12, 0),
        path=root / name,
        is_directory=is_directory,
    )


class OrganizingRuleTests(unittest.TestCase):
    def test_normalize_extensions(self) -> None:
        self.assertEqual(
            normalize_extensions("JPG, .png；webp jpg"),
            (".jpg", ".png", ".webp"),
        )
        with self.assertRaises(RuleValidationError):
            normalize_extensions("../jpg")

    def test_normalize_keywords(self) -> None:
        self.assertEqual(
            normalize_keywords("作业, 论文；报告 作业"),
            ("作业", "论文", "报告"),
        )

    def test_all_match_types(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            image = make_item(root, "photo.JPG", "图片", ".jpg")
            compound_archive = make_item(root, "backup.tar.gz", "压缩包", ".gz")
            song = make_item(root, "song.flac", "音乐", ".flac")
            course_folder = make_item(root, "课程资料", "文件夹", "", True)
            homework = make_item(root, "物理课程作业.docx", "文档", ".docx")

            extension_rule = OrganizingRule.create(
                name="图片扩展名",
                match_type=MatchType.EXTENSIONS,
                extensions="jpg, png",
                target=str(root),
            )
            compound_extension_rule = OrganizingRule.create(
                name="复合扩展名",
                match_type=MatchType.EXTENSIONS,
                extensions=".tar.gz",
                target=str(root),
            )
            type_rule = OrganizingRule.create(
                name="音乐类型",
                match_type=MatchType.FILE_TYPE,
                file_type="音乐",
                target=str(root),
            )
            folder_rule = OrganizingRule.create(
                name="课程文件夹",
                match_type=MatchType.FOLDER_NAME,
                folder_contains="课程",
                target=str(root),
            )
            keyword_rule = OrganizingRule.create(
                name="学习关键词",
                match_type=MatchType.KEYWORDS,
                keywords="作业,论文,报告,实验,课程",
                target=str(root),
            )

            self.assertTrue(extension_rule.matches(image))
            self.assertFalse(extension_rule.matches(song))
            self.assertTrue(compound_extension_rule.matches(compound_archive))
            self.assertTrue(type_rule.matches(song))
            self.assertTrue(folder_rule.matches(course_folder))
            self.assertFalse(folder_rule.matches(image))
            self.assertTrue(keyword_rule.matches(homework))
            self.assertFalse(keyword_rule.matches(course_folder))

    def test_validation_rejects_relative_target_and_empty_match(self) -> None:
        with self.assertRaises(RuleValidationError):
            OrganizingRule.create(
                name="无效路径",
                match_type=MatchType.EXTENSIONS,
                extensions="jpg",
                target="relative/path",
            )
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(RuleValidationError):
                OrganizingRule.create(
                    name="空扩展名",
                    match_type=MatchType.EXTENSIONS,
                    target=temp_dir,
                )


class RuleRepositoryTests(unittest.TestCase):
    def test_crud_persists_rules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repository = RuleRepository(root / "rules.json")
            rule = OrganizingRule.create(
                name="图片",
                match_type=MatchType.EXTENSIONS,
                extensions="jpg,png",
                target=str(root),
            )

            rules = repository.add(rule)
            self.assertEqual(rules, [rule])
            self.assertEqual(repository.load(), [rule])

            updated = OrganizingRule.create(
                rule_id=rule.id,
                name="图片文件",
                match_type=MatchType.FILE_TYPE,
                file_type="图片",
                target=str(root),
            )
            self.assertEqual(repository.update(updated), [updated])
            self.assertEqual(repository.delete(updated.id), [])
            self.assertEqual(repository.load(), [])

    def test_duplicate_names_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repository = RuleRepository(root / "rules.json")
            first = OrganizingRule.create(
                name="文档",
                match_type=MatchType.FILE_TYPE,
                file_type="文档",
                target=str(root),
            )
            duplicate = OrganizingRule.create(
                name="文档",
                match_type=MatchType.EXTENSIONS,
                extensions="pdf",
                target=str(root),
            )
            with self.assertRaises(RuleValidationError):
                repository.save([first, duplicate])

    def test_legacy_example_format_is_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "rules.json"
            config_path.write_text(
                json.dumps(
                    {
                        "name": "图片",
                        "extensions": [".jpg", ".png"],
                        "target": str(root),
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            rule = RuleRepository(config_path).load()[0]
            self.assertEqual(rule.name, "图片")
            self.assertEqual(rule.match_type, MatchType.EXTENSIONS)
            self.assertEqual(rule.extensions, (".jpg", ".png"))


if __name__ == "__main__":
    unittest.main()
