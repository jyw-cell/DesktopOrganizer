"""Desktop Organizer 应用入口。"""

from __future__ import annotations

import argparse
import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox

from core.paths import AppPaths
from ui.main_window import MainWindow


APP_NAME = "Desktop Organizer"
APP_VERSION = "1.0.0"


def create_application(paths: AppPaths, argv: list[str] | None = None) -> QApplication:
    """创建并配置全局 QApplication。"""
    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("DesktopOrganizer")
    app.setStyle("Fusion")

    default_font = QFont("Microsoft YaHei UI", 10)
    default_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(default_font)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    if paths.icon_ico.is_file():
        app.setWindowIcon(QIcon(str(paths.icon_ico)))
    return app


def main() -> int:
    """启动主窗口并进入 Qt 事件循环。"""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--organize-now", action="store_true")
    arguments, qt_arguments = parser.parse_known_args()

    paths = AppPaths.create()
    # 移除应用自定义参数，避免 Qt 把 --organize-now 当作未知 Qt 选项。
    app = create_application(paths, [sys.argv[0], *qt_arguments])
    try:
        paths.initialize()
    except OSError as exc:
        QMessageBox.critical(
            None,
            "初始化失败",
            f"无法创建用户配置目录：\n{paths.data_root}\n\n{exc}",
        )
        return 1

    window = MainWindow(paths)
    window.show()
    if arguments.organize_now:
        QTimer.singleShot(700, window.request_organize)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
