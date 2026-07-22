"""分类规则模型、匹配逻辑与 JSON 持久化。"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable, Mapping, Sequence
from uuid import uuid4

from core.scanner import DesktopItem, FILE_TYPE_GROUPS


class RuleValidationError(ValueError):
    """规则字段不完整或不合法。"""


class RuleStorageError(RuntimeError):
    """规则配置文件无法读取或写入。"""


class RuleNotFoundError(LookupError):
    """编辑或删除的规则不存在。"""


class MatchType(str, Enum):
    """支持的规则匹配方式。"""

    EXTENSIONS = "extensions"
    FILE_TYPE = "file_type"
    FOLDER_NAME = "folder_name"
    KEYWORDS = "keywords"

    @property
    def label(self) -> str:
        return {
            MatchType.EXTENSIONS: "扩展名匹配",
            MatchType.FILE_TYPE: "文件类型匹配",
            MatchType.FOLDER_NAME: "文件夹名称匹配",
            MatchType.KEYWORDS: "文件名关键词匹配",
        }[self]


PRESET_FILE_TYPES: tuple[str, ...] = tuple(FILE_TYPE_GROUPS)
_EXTENSION_SPLITTER = re.compile(r"[\s,;，；]+")
_KEYWORD_SPLITTER = re.compile(r"[\s,;，；]+")


def normalize_extensions(values: str | Iterable[str]) -> tuple[str, ...]:
    """把用户输入转换为小写、带点且去重的扩展名元组。"""
    if isinstance(values, str):
        raw_values = _EXTENSION_SPLITTER.split(values.strip())
    else:
        raw_values: list[str] = []
        for value in values:
            raw_values.extend(_EXTENSION_SPLITTER.split(str(value).strip()))

    normalized: list[str] = []
    seen: set[str] = set()
    for raw_value in raw_values:
        extension = raw_value.strip().casefold()
        if not extension:
            continue
        if not extension.startswith("."):
            extension = "." + extension
        if (
            len(extension) < 2
            or extension == "."
            or any(character in extension for character in ("/", "\\", ":", "*", "?", '"', "<", ">", "|"))
        ):
            raise RuleValidationError(f"无效扩展名：{raw_value}")
        if extension not in seen:
            normalized.append(extension)
            seen.add(extension)
    return tuple(normalized)


def normalize_keywords(values: str | Iterable[str]) -> tuple[str, ...]:
    """规范化、去重文件名关键词。"""
    if isinstance(values, str):
        raw_values = _KEYWORD_SPLITTER.split(values.strip())
    else:
        raw_values: list[str] = []
        for value in values:
            raw_values.extend(_KEYWORD_SPLITTER.split(str(value).strip()))
    keywords: list[str] = []
    seen: set[str] = set()
    for value in raw_values:
        keyword = value.strip().casefold()
        if keyword and keyword not in seen:
            keywords.append(keyword)
            seen.add(keyword)
    return tuple(keywords)


@dataclass(frozen=True, slots=True)
class OrganizingRule:
    """一条可持久化、可直接匹配桌面项目的整理规则。"""

    id: str
    name: str
    match_type: MatchType
    target: str
    extensions: tuple[str, ...] = ()
    file_type: str = ""
    folder_contains: str = ""
    keywords: tuple[str, ...] = ()
    enabled: bool = True

    def __post_init__(self) -> None:
        rule_id = self.id.strip()
        name = self.name.strip()
        target = self.target.strip()
        match_type = (
            self.match_type
            if isinstance(self.match_type, MatchType)
            else MatchType(self.match_type)
        )
        extensions = normalize_extensions(self.extensions)
        file_type = self.file_type.strip()
        folder_contains = self.folder_contains.strip()
        keywords = normalize_keywords(self.keywords)

        if not rule_id:
            raise RuleValidationError("规则 ID 不能为空。")
        if not name:
            raise RuleValidationError("规则名称不能为空。")
        if not target:
            raise RuleValidationError("目标文件夹不能为空。")
        if not Path(target).expanduser().is_absolute():
            raise RuleValidationError("目标文件夹必须使用绝对路径。")
        if match_type is MatchType.EXTENSIONS and not extensions:
            raise RuleValidationError("扩展名匹配至少需要填写一个扩展名。")
        if match_type is MatchType.FILE_TYPE and file_type not in PRESET_FILE_TYPES:
            raise RuleValidationError("请选择有效的预设文件类型。")
        if match_type is MatchType.FOLDER_NAME and not folder_contains:
            raise RuleValidationError("请输入文件夹名称包含的文字。")
        if match_type is MatchType.KEYWORDS and not keywords:
            raise RuleValidationError("文件名关键词匹配至少需要一个关键词。")

        object.__setattr__(self, "id", rule_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "match_type", match_type)
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "extensions", extensions)
        object.__setattr__(self, "file_type", file_type)
        object.__setattr__(self, "folder_contains", folder_contains)
        object.__setattr__(self, "keywords", keywords)
        object.__setattr__(self, "enabled", bool(self.enabled))

    @classmethod
    def create(
        cls,
        *,
        name: str,
        match_type: MatchType,
        target: str,
        extensions: str | Iterable[str] = (),
        file_type: str = "",
        folder_contains: str = "",
        keywords: str | Iterable[str] = (),
        rule_id: str | None = None,
        enabled: bool = True,
    ) -> "OrganizingRule":
        """创建新规则，并自动生成稳定 ID。"""
        return cls(
            id=rule_id or uuid4().hex,
            name=name,
            match_type=match_type,
            target=target,
            extensions=normalize_extensions(extensions),
            file_type=file_type,
            folder_contains=folder_contains,
            keywords=normalize_keywords(keywords),
            enabled=enabled,
        )

    @property
    def match_summary(self) -> str:
        """返回规则列表中使用的简短匹配说明。"""
        if self.match_type is MatchType.EXTENSIONS:
            return " / ".join(self.extensions)
        if self.match_type is MatchType.FILE_TYPE:
            extensions = FILE_TYPE_GROUPS.get(self.file_type, ())
            extension_hint = " / ".join(sorted(extensions))
            return f"{self.file_type}（{extension_hint}）"
        if self.match_type is MatchType.FOLDER_NAME:
            return f"名称包含“{self.folder_contains}”"
        return " / ".join(self.keywords)

    def matches(self, item: DesktopItem) -> bool:
        """判断桌面项目是否命中本规则。"""
        if not self.enabled:
            return False
        if self.match_type is MatchType.EXTENSIONS:
            normalized_name = item.name.casefold()
            return not item.is_directory and any(
                normalized_name.endswith(extension) for extension in self.extensions
            )
        if self.match_type is MatchType.FILE_TYPE:
            return not item.is_directory and item.category == self.file_type
        if self.match_type is MatchType.FOLDER_NAME:
            return item.is_directory and self.folder_contains.casefold() in item.name.casefold()
        normalized_name = item.name.casefold()
        return not item.is_directory and any(
            keyword in normalized_name for keyword in self.keywords
        )

    def to_dict(self) -> dict[str, object]:
        """转换为 JSON 可序列化对象。"""
        return {
            "id": self.id,
            "name": self.name,
            "match_type": self.match_type.value,
            "extensions": list(self.extensions),
            "file_type": self.file_type,
            "folder_contains": self.folder_contains,
            "keywords": list(self.keywords),
            "target": self.target,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "OrganizingRule":
        """从当前或早期示例格式恢复规则。"""
        if not isinstance(data, Mapping):
            raise RuleValidationError("规则数据必须是 JSON 对象。")

        raw_extensions = data.get("extensions", ())
        extensions: str | Iterable[str]
        if isinstance(raw_extensions, str):
            extensions = raw_extensions
        elif isinstance(raw_extensions, Iterable):
            extensions = tuple(str(value) for value in raw_extensions)
        else:
            raise RuleValidationError("extensions 必须是字符串或数组。")

        raw_match_type = data.get("match_type")
        if raw_match_type is None:
            # 兼容需求文档中的早期 {name, extensions, target} 示例。
            raw_match_type = MatchType.EXTENSIONS.value
        try:
            match_type = MatchType(str(raw_match_type))
        except ValueError as exc:
            raise RuleValidationError(f"未知匹配方式：{raw_match_type}") from exc

        raw_keywords = data.get("keywords", ())
        if isinstance(raw_keywords, str):
            keywords: str | Iterable[str] = raw_keywords
        elif isinstance(raw_keywords, Iterable):
            keywords = tuple(str(value) for value in raw_keywords)
        else:
            raise RuleValidationError("keywords 必须是字符串或数组。")

        return cls.create(
            rule_id=str(data.get("id") or uuid4().hex),
            name=str(data.get("name") or ""),
            match_type=match_type,
            target=str(data.get("target") or ""),
            extensions=extensions,
            file_type=str(data.get("file_type") or ""),
            folder_contains=str(data.get("folder_contains") or ""),
            keywords=keywords,
            enabled=bool(data.get("enabled", True)),
        )


class RuleRepository:
    """使用 JSON 文件保存规则，并提供原子化 CRUD 操作。"""

    CONFIG_VERSION = 1

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.config_path = (
            Path(config_path)
            if config_path is not None
            else Path(__file__).resolve().parents[1] / "data" / "rules.json"
        )

    def load(self) -> list[OrganizingRule]:
        """读取并校验全部规则；配置不存在时返回空列表。"""
        if not self.config_path.exists():
            return []
        try:
            payload = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuleStorageError(f"无法读取规则配置：{self.config_path}") from exc

        if isinstance(payload, list):
            raw_rules = payload
        elif isinstance(payload, dict) and "rules" in payload:
            raw_rules = payload["rules"]
        elif isinstance(payload, dict) and "name" in payload:
            raw_rules = [payload]
        else:
            raise RuleStorageError("规则配置格式不正确。")
        if not isinstance(raw_rules, list):
            raise RuleStorageError("rules 字段必须是数组。")

        try:
            rules = [OrganizingRule.from_dict(item) for item in raw_rules]
            self._validate_collection(rules)
        except (RuleValidationError, TypeError, ValueError) as exc:
            raise RuleStorageError(f"规则配置包含无效数据：{exc}") from exc
        return rules

    def save(self, rules: Sequence[OrganizingRule]) -> None:
        """原子化保存全部规则，避免写入中断破坏原配置。"""
        self._validate_collection(rules)
        payload = {
            "version": self.CONFIG_VERSION,
            "rules": [rule.to_dict() for rule in rules],
        }
        temporary_path = self.config_path.with_name(self.config_path.name + ".tmp")
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temporary_path, self.config_path)
        except OSError as exc:
            raise RuleStorageError(f"无法保存规则配置：{self.config_path}") from exc
        finally:
            if temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError:
                    pass

    def add(self, rule: OrganizingRule) -> list[OrganizingRule]:
        """新增规则并立即保存。"""
        rules = self.load()
        rules.append(rule)
        self.save(rules)
        return rules

    def update(self, rule: OrganizingRule) -> list[OrganizingRule]:
        """按 ID 更新规则并立即保存。"""
        rules = self.load()
        for index, existing in enumerate(rules):
            if existing.id == rule.id:
                rules[index] = rule
                self.save(rules)
                return rules
        raise RuleNotFoundError(f"找不到规则：{rule.id}")

    def delete(self, rule_id: str) -> list[OrganizingRule]:
        """按 ID 删除规则并立即保存。"""
        rules = self.load()
        remaining = [rule for rule in rules if rule.id != rule_id]
        if len(remaining) == len(rules):
            raise RuleNotFoundError(f"找不到规则：{rule_id}")
        self.save(remaining)
        return remaining

    @staticmethod
    def _validate_collection(rules: Sequence[OrganizingRule]) -> None:
        """确保规则 ID 和名称唯一，防止编辑时产生歧义。"""
        ids: set[str] = set()
        names: set[str] = set()
        for rule in rules:
            if not isinstance(rule, OrganizingRule):
                raise RuleValidationError("规则列表包含无效对象。")
            normalized_name = rule.name.casefold()
            if rule.id in ids:
                raise RuleValidationError(f"规则 ID 重复：{rule.id}")
            if normalized_name in names:
                raise RuleValidationError(f"规则名称重复：{rule.name}")
            ids.add(rule.id)
            names.add(normalized_name)
