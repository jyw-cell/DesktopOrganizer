"""运行时资源路径与用户数据目录管理。"""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class AppPaths:
    """应用资源和可写用户数据路径集合。"""

    resource_root: Path
    data_root: Path

    @classmethod
    def create(
        cls,
        *,
        resource_root: str | Path | None = None,
        data_root: str | Path | None = None,
    ) -> "AppPaths":
        if resource_root is None:
            bundled_root = getattr(sys, "_MEIPASS", None)
            resource_root = (
                Path(bundled_root)
                if bundled_root
                else Path(__file__).resolve().parents[1]
            )
        if data_root is None:
            local_app_data = os.environ.get("LOCALAPPDATA")
            data_root = (
                Path(local_app_data) / "DesktopOrganizer"
                if local_app_data
                else Path.home() / ".desktop_organizer"
            )
        return cls(Path(resource_root), Path(data_root).expanduser())

    @property
    def rules_path(self) -> Path:
        return self.data_root / "rules.json"

    @property
    def history_path(self) -> Path:
        return self.data_root / "history.json"

    @property
    def settings_path(self) -> Path:
        return self.data_root / "settings.json"

    @property
    def backup_root(self) -> Path:
        return self.data_root / "overwrite_backups"

    @property
    def icon_png(self) -> Path:
        return self.resource_root / "resources" / "app_icon.png"

    @property
    def icon_ico(self) -> Path:
        return self.resource_root / "resources" / "app_icon.ico"

    def initialize(self) -> None:
        """创建用户目录，并首次复制项目内置的空白配置。"""
        self.data_root.mkdir(parents=True, exist_ok=True)
        seed_directory = self.resource_root / "data"
        for filename, destination in (
            ("rules.json", self.rules_path),
            ("history.json", self.history_path),
            ("settings.json", self.settings_path),
        ):
            source = seed_directory / filename
            if not destination.exists() and source.is_file():
                shutil.copy2(source, destination)
