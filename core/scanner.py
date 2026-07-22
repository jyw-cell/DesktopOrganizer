"""桌面扫描服务。

本模块只读取桌面第一层项目的元数据，不会打开文件内容，也不会修改文件。
Windows 下使用 Known Folder API 获取真实桌面路径，可兼容 OneDrive 等重定向场景。
"""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable
from uuid import UUID


FILE_TYPE_GROUPS: dict[str, frozenset[str]] = {
    "图片": frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico"}),
    "视频": frozenset({".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v"}),
    "音乐": frozenset({".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".wma"}),
    "文档": frozenset(
        {
            ".doc",
            ".docx",
            ".pdf",
            ".txt",
            ".rtf",
            ".xls",
            ".xlsx",
            ".csv",
            ".ppt",
            ".pptx",
            ".md",
        }
    ),
    "压缩包": frozenset({".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"}),
    "安装程序": frozenset({".exe", ".msi", ".msix", ".appx"}),
}


class DesktopScanError(RuntimeError):
    """桌面目录无法识别或读取时抛出的异常。"""


@dataclass(frozen=True, slots=True)
class ScanIssue:
    """单个桌面项目的读取错误。"""

    path: Path
    message: str


@dataclass(frozen=True, slots=True)
class DesktopItem:
    """桌面项目的只读元数据。"""

    name: str
    category: str
    extension: str
    size_bytes: int | None
    modified_at: datetime
    path: Path
    is_directory: bool

    @property
    def parent_path(self) -> Path:
        """项目当前所在目录。"""
        return self.path.parent

    @property
    def size_text(self) -> str:
        """用于界面显示的可读文件大小。"""
        if self.size_bytes is None:
            return "—"
        return format_file_size(self.size_bytes)

    @property
    def modified_text(self) -> str:
        """用于界面显示的修改时间。"""
        return self.modified_at.strftime("%Y-%m-%d %H:%M")


@dataclass(frozen=True, slots=True)
class ScanResult:
    """一次桌面扫描的完整结果。"""

    desktop_path: Path
    items: tuple[DesktopItem, ...]
    issues: tuple[ScanIssue, ...]
    skipped_shortcuts: int = 0
    skipped_system_items: int = 0
    skipped_protected_items: int = 0

    @property
    def skipped_total(self) -> int:
        """因安全规则被跳过的项目数量。"""
        return (
            self.skipped_shortcuts
            + self.skipped_system_items
            + self.skipped_protected_items
        )


class _GUID(ctypes.Structure):
    """Windows GUID 的 ctypes 表示。"""

    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_text(cls, value: str) -> "_GUID":
        return cls.from_buffer_copy(UUID(value).bytes_le)


def detect_desktop_path() -> Path:
    """识别当前用户的桌面目录。

    Windows 优先使用 SHGetKnownFolderPath，失败时尝试常见目录。非 Windows
    平台保留回退逻辑，方便核心模块的自动化测试。
    """
    candidates: list[Path] = []

    if os.name == "nt":
        try:
            # FOLDERID_Desktop
            folder_id = _GUID.from_text("B4BFCC3A-DB2C-424C-B029-7FE99A87C641")
            path_pointer = ctypes.c_wchar_p()
            shell32 = ctypes.windll.shell32
            shell32.SHGetKnownFolderPath.argtypes = [
                ctypes.POINTER(_GUID),
                ctypes.c_uint32,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_wchar_p),
            ]
            shell32.SHGetKnownFolderPath.restype = ctypes.c_long
            result = shell32.SHGetKnownFolderPath(
                ctypes.byref(folder_id), 0, None, ctypes.byref(path_pointer)
            )
            if result == 0 and path_pointer.value:
                candidates.append(Path(path_pointer.value))
            if path_pointer:
                ctypes.windll.ole32.CoTaskMemFree(path_pointer)
        except (AttributeError, OSError, ValueError):
            # API 不可用时继续使用下面的安全回退目录。
            pass

        one_drive = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer")
        if one_drive:
            candidates.append(Path(one_drive) / "Desktop")

    candidates.append(Path.home() / "Desktop")

    for candidate in candidates:
        expanded = candidate.expanduser()
        if expanded.is_dir():
            return expanded.resolve()

    raise DesktopScanError("无法找到当前 Windows 用户的桌面目录。")


def classify_path(path: Path, is_directory: bool | None = None) -> str:
    """根据目录属性和扩展名返回中文文件类型。"""
    if is_directory is None:
        is_directory = path.is_dir()
    if is_directory:
        return "文件夹"

    extension = path.suffix.casefold()
    for category, extensions in FILE_TYPE_GROUPS.items():
        if extension in extensions:
            return category
    return extension[1:].upper() + " 文件" if extension else "无扩展名文件"


def format_file_size(size_bytes: int) -> str:
    """将字节数格式化为 B、KB、MB、GB 或 TB。"""
    if size_bytes < 0:
        raise ValueError("文件大小不能为负数")

    size = float(size_bytes)
    units = ("B", "KB", "MB", "GB", "TB")
    for index, unit in enumerate(units):
        if size < 1024 or unit == units[-1]:
            if index == 0:
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


class DesktopScanner:
    """读取桌面第一层项目并生成结构化扫描结果。"""

    _FILE_ATTRIBUTE_SYSTEM = 0x4
    _INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF

    def __init__(
        self,
        desktop_path: str | Path | None = None,
        excluded_paths: Iterable[str | Path] | None = None,
    ) -> None:
        self._desktop_path = Path(desktop_path).expanduser() if desktop_path else None
        protected = list(excluded_paths or ())
        protected.extend(self._default_protected_paths())
        self._excluded_paths = tuple(self._safe_resolve(Path(path)) for path in protected)

    @property
    def desktop_path(self) -> Path:
        """返回本次服务使用的桌面路径。"""
        if self._desktop_path is None:
            self._desktop_path = detect_desktop_path()
        path = self._safe_resolve(self._desktop_path)
        if not path.is_dir():
            raise DesktopScanError(f"桌面目录不存在或不可访问：{path}")
        return path

    def scan(self) -> ScanResult:
        """扫描桌面第一层文件和文件夹，不递归读取文件夹内容。"""
        desktop_path = self.desktop_path
        try:
            entries = sorted(desktop_path.iterdir(), key=lambda item: item.name.casefold())
        except OSError as exc:
            raise DesktopScanError(f"无法读取桌面目录：{desktop_path}") from exc

        items: list[DesktopItem] = []
        issues: list[ScanIssue] = []
        skipped_shortcuts = 0
        skipped_system_items = 0
        skipped_protected_items = 0

        for entry in entries:
            if entry.suffix.casefold() == ".lnk":
                skipped_shortcuts += 1
                continue
            if self._is_system_item(entry):
                skipped_system_items += 1
                continue
            if self._is_protected(entry):
                skipped_protected_items += 1
                continue

            try:
                is_directory = entry.is_dir()
                stat = entry.stat()
                items.append(
                    DesktopItem(
                        name=entry.name,
                        category=classify_path(entry, is_directory),
                        extension="" if is_directory else entry.suffix.casefold(),
                        size_bytes=None if is_directory else stat.st_size,
                        modified_at=datetime.fromtimestamp(stat.st_mtime),
                        path=self._safe_resolve(entry),
                        is_directory=is_directory,
                    )
                )
            except (OSError, ValueError) as exc:
                issues.append(ScanIssue(path=entry, message=str(exc)))

        return ScanResult(
            desktop_path=desktop_path,
            items=tuple(items),
            issues=tuple(issues),
            skipped_shortcuts=skipped_shortcuts,
            skipped_system_items=skipped_system_items,
            skipped_protected_items=skipped_protected_items,
        )

    @staticmethod
    def _safe_resolve(path: Path) -> Path:
        """尽量规范化路径；权限不足时返回绝对路径。"""
        try:
            return path.resolve(strict=False)
        except OSError:
            return path.absolute()

    @staticmethod
    def _default_protected_paths() -> tuple[Path, ...]:
        """返回应用源码目录、启动脚本和打包后 exe 等保护路径。"""
        project_root = Path(__file__).resolve().parents[1]
        paths = {
            project_root,
            Path(sys.executable),
            Path(sys.argv[0]),
        }
        return tuple(paths)

    def _is_protected(self, entry: Path) -> bool:
        """判断项目是否是应用本身，或是否包含应用文件。"""
        resolved_entry = self._safe_resolve(entry)
        for protected in self._excluded_paths:
            if resolved_entry == protected:
                return True
            try:
                # 若应用项目位于桌面的某个文件夹中，保护整个文件夹。
                protected.relative_to(resolved_entry)
                return True
            except ValueError:
                continue
        return False

    def _is_system_item(self, path: Path) -> bool:
        """Windows 下过滤具有 SYSTEM 属性的系统管理文件。"""
        if os.name != "nt":
            return False
        try:
            attributes = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        except (AttributeError, OSError):
            return False
        if attributes == self._INVALID_FILE_ATTRIBUTES:
            return False
        return bool(attributes & self._FILE_ATTRIBUTE_SYSTEM)
