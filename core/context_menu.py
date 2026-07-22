"""Windows 桌面背景右键菜单的当前用户级安装与移除。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


class ContextMenuError(RuntimeError):
    """右键菜单操作失败。"""


REGISTRY_PATH = r"Software\Classes\Directory\Background\shell\DesktopOrganizer"


def build_launch_command(project_root: str | Path | None = None) -> str:
    """生成适用于注册表 command 值的安全 Windows 命令行。"""
    if getattr(sys, "frozen", False):
        arguments = [sys.executable, "--organize-now"]
    else:
        root = Path(project_root) if project_root else Path(__file__).resolve().parents[1]
        arguments = [sys.executable, str(root / "main.py"), "--organize-now"]
    return subprocess.list2cmdline(arguments)


def install_context_menu(icon_path: str | Path | None = None) -> None:
    """在 HKCU 下安装桌面背景菜单，无需管理员权限。"""
    if os.name != "nt":
        raise ContextMenuError("右键菜单仅支持 Windows。")
    try:
        import winreg

        # 单文件 EXE 的资源目录是临时目录，注册表图标应指向永久的 EXE。
        effective_icon = sys.executable if getattr(sys, "frozen", False) else icon_path

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH) as menu_key:
            winreg.SetValueEx(
                menu_key,
                "",
                0,
                winreg.REG_SZ,
                "使用 Desktop Organizer 整理",
            )
            if effective_icon:
                winreg.SetValueEx(
                    menu_key,
                    "Icon",
                    0,
                    winreg.REG_SZ,
                    str(effective_icon),
                )
        with winreg.CreateKey(
            winreg.HKEY_CURRENT_USER,
            REGISTRY_PATH + r"\command",
        ) as command_key:
            winreg.SetValueEx(
                command_key,
                "",
                0,
                winreg.REG_SZ,
                build_launch_command(),
            )
    except OSError as exc:
        raise ContextMenuError(f"安装右键菜单失败：{exc}") from exc


def uninstall_context_menu() -> None:
    """移除 Desktop Organizer 创建的当前用户级菜单项。"""
    if os.name != "nt":
        raise ContextMenuError("右键菜单仅支持 Windows。")
    try:
        import winreg

        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH + r"\command")
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH)
        except FileNotFoundError:
            return
    except OSError as exc:
        raise ContextMenuError(f"移除右键菜单失败：{exc}") from exc


def is_context_menu_installed() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRY_PATH):
            return True
    except OSError:
        return False
