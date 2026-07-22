"""应用设置模型与 JSON 持久化。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.organizer import ConflictPolicy


class SettingsStorageError(RuntimeError):
    """设置文件无法读取或保存。"""


@dataclass(frozen=True, slots=True)
class AppSettings:
    """用户可配置的运行选项。"""

    conflict_policy: ConflictPolicy = ConflictPolicy.AUTO_RENAME
    auto_organize_enabled: bool = False
    auto_organize_time: str = "22:00"
    minimize_to_tray: bool = True
    last_auto_run_date: str = ""

    def __post_init__(self) -> None:
        policy = (
            self.conflict_policy
            if isinstance(self.conflict_policy, ConflictPolicy)
            else ConflictPolicy(self.conflict_policy)
        )
        try:
            datetime.strptime(self.auto_organize_time, "%H:%M")
        except ValueError as exc:
            raise ValueError("自动整理时间必须使用 HH:mm 格式。") from exc
        object.__setattr__(self, "conflict_policy", policy)
        object.__setattr__(self, "auto_organize_enabled", bool(self.auto_organize_enabled))
        object.__setattr__(self, "minimize_to_tray", bool(self.minimize_to_tray))

    def to_dict(self) -> dict[str, object]:
        return {
            "conflict_policy": self.conflict_policy.value,
            "auto_organize_enabled": self.auto_organize_enabled,
            "auto_organize_time": self.auto_organize_time,
            "minimize_to_tray": self.minimize_to_tray,
            "last_auto_run_date": self.last_auto_run_date,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "AppSettings":
        return cls(
            conflict_policy=ConflictPolicy(
                str(data.get("conflict_policy", ConflictPolicy.AUTO_RENAME.value))
            ),
            auto_organize_enabled=bool(data.get("auto_organize_enabled", False)),
            auto_organize_time=str(data.get("auto_organize_time", "22:00")),
            minimize_to_tray=bool(data.get("minimize_to_tray", True)),
            last_auto_run_date=str(data.get("last_auto_run_date", "")),
        )


def is_auto_run_due(settings: AppSettings, now: datetime) -> bool:
    """判断今天是否已经到达计划时间且尚未执行。"""
    if not settings.auto_organize_enabled:
        return False
    today = now.date().isoformat()
    if settings.last_auto_run_date == today:
        return False
    scheduled = datetime.strptime(settings.auto_organize_time, "%H:%M").time()
    return now.time().replace(second=0, microsecond=0) >= scheduled


class SettingsRepository:
    """原子化保存单个设置对象。"""

    CONFIG_VERSION = 1

    def __init__(self, config_path: str | Path) -> None:
        self.config_path = Path(config_path)

    def load(self) -> AppSettings:
        if not self.config_path.exists():
            return AppSettings()
        try:
            payload = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("设置根节点必须是对象。")
            raw_settings = payload.get("settings", payload)
            if not isinstance(raw_settings, dict):
                raise ValueError("settings 字段必须是对象。")
            return AppSettings.from_dict(raw_settings)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise SettingsStorageError(f"无法读取应用设置：{self.config_path}；{exc}") from exc

    def save(self, settings: AppSettings) -> None:
        payload = {
            "version": self.CONFIG_VERSION,
            "settings": settings.to_dict(),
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
            raise SettingsStorageError(f"无法保存应用设置：{self.config_path}") from exc
        finally:
            if temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError:
                    pass
