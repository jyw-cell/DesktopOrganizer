"""Desktop Organizer 主窗口及功能页面。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from PyQt6.QtCore import Qt, QTime, QTimer
from PyQt6.QtGui import QAction, QCloseEvent, QIcon
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QMenu,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.context_menu import (
    ContextMenuError,
    install_context_menu,
    is_context_menu_installed,
    uninstall_context_menu,
)
from core.organizer import ConflictPolicy, ExecutionReport, FileOrganizer, MoveStatus
from core.paths import AppPaths
from core.history import (
    HistoryBatch,
    HistoryManager,
    HistoryRepository,
    HistoryStorageError,
    NoUndoAvailableError,
    UndoReport,
    UndoStatus,
)
from core.rules import (
    OrganizingRule,
    RuleNotFoundError,
    RuleRepository,
    RuleStorageError,
    RuleValidationError,
)
from core.scanner import DesktopScanError, DesktopScanner, ScanResult
from core.settings import (
    AppSettings,
    SettingsRepository,
    SettingsStorageError,
    is_auto_run_due,
)
from ui.preview_dialog import PreviewDialog
from ui.rule_dialog import RuleDialog
from ui.styles import APP_STYLE


class StatCard(QFrame):
    """首页统计信息卡片。"""

    def __init__(self, title: str, value: str, accent: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("statCard")
        self.setMinimumHeight(108)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        accent_bar = QFrame()
        accent_bar.setFixedSize(5, 46)
        accent_bar.setStyleSheet(f"background: {accent}; border-radius: 2px;")

        self.value_label = QLabel(value)
        self.value_label.setObjectName("statValue")
        title_label = QLabel(title)
        title_label.setObjectName("statLabel")

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        text_layout.addWidget(self.value_label)
        text_layout.addWidget(title_label)

        row = QHBoxLayout(self)
        row.setContentsMargins(20, 18, 20, 18)
        row.setSpacing(15)
        row.addWidget(accent_bar)
        row.addLayout(text_layout)
        row.addStretch()

    def set_value(self, value: int | str) -> None:
        """更新统计值。"""
        self.value_label.setText(str(value))


class PageHeader(QWidget):
    """统一的页面标题区域。"""

    def __init__(self, title: str, subtitle: str, parent=None) -> None:
        super().__init__(parent)
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("pageSubtitle")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(title_label)
        layout.addWidget(subtitle_label)


class HomePage(QWidget):
    """首页：显示统计卡片、扫描入口和桌面项目列表。"""

    def __init__(self, action_handler: Callable[[str], None], parent=None) -> None:
        super().__init__(parent)
        self.action_handler = action_handler

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 28)
        root.setSpacing(18)
        root.addWidget(PageHeader("首页", "掌握桌面状态，安全地开始一次整理。"))

        cards = QHBoxLayout()
        cards.setSpacing(16)
        self.desktop_count_card = StatCard("桌面项目数量", "--", "#2563eb")
        self.organizable_count_card = StatCard("可整理文件", "0", "#16a34a")
        self.rule_count_card = StatCard("已设置规则", "0", "#f59e0b")
        cards.addWidget(self.desktop_count_card)
        cards.addWidget(self.organizable_count_card)
        cards.addWidget(self.rule_count_card)
        root.addLayout(cards)

        scan_card = QFrame()
        scan_card.setObjectName("contentCard")
        scan_layout = QVBoxLayout(scan_card)
        scan_layout.setContentsMargins(22, 18, 22, 18)
        scan_layout.setSpacing(12)

        toolbar = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        scan_title = QLabel("桌面扫描结果")
        scan_title.setObjectName("sectionTitle")
        scan_hint = QLabel("仅读取桌面第一层项目；快捷方式和应用自身会被跳过。")
        scan_hint.setObjectName("mutedText")
        title_box.addWidget(scan_title)
        title_box.addWidget(scan_hint)
        toolbar.addLayout(title_box)
        toolbar.addStretch()

        start_button = QPushButton("开始整理")
        start_button.setObjectName("primaryButton")
        start_button.clicked.connect(lambda: self.action_handler("开始整理"))
        self.scan_button = QPushButton("重新扫描")
        self.scan_button.setObjectName("secondaryButton")
        self.scan_button.clicked.connect(lambda: self.action_handler("扫描桌面"))
        toolbar.addWidget(start_button)
        toolbar.addWidget(self.scan_button)
        scan_layout.addLayout(toolbar)

        self.scan_table = QTableWidget(0, 5)
        self.scan_table.setHorizontalHeaderLabels(
            ["文件名", "文件类型", "大小", "修改时间", "当前路径"]
        )
        self.scan_table.setAlternatingRowColors(True)
        self.scan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.scan_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.scan_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.scan_table.setSortingEnabled(True)
        self.scan_table.setWordWrap(False)
        self.scan_table.verticalHeader().setVisible(False)
        table_header = self.scan_table.horizontalHeader()
        table_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        scan_layout.addWidget(self.scan_table, 1)

        self.scan_status = QLabel("正在识别桌面路径……")
        self.scan_status.setObjectName("mutedText")
        self.scan_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scan_layout.addWidget(self.scan_status)
        root.addWidget(scan_card, 1)

    def set_scan_busy(self, busy: bool) -> None:
        """切换扫描按钮和状态提示。"""
        self.scan_button.setEnabled(not busy)
        self.scan_button.setText("扫描中…" if busy else "重新扫描")
        if busy:
            self.scan_status.setText("正在读取桌面项目元数据……")

    def show_scan_error(self, message: str) -> None:
        """在首页展示扫描失败信息。"""
        self.desktop_count_card.set_value("--")
        self.scan_table.setRowCount(0)
        self.scan_status.setText(f"扫描失败：{message}")

    def apply_scan_result(self, result: ScanResult) -> None:
        """把结构化扫描结果填充到首页表格。"""
        self.desktop_count_card.set_value(len(result.items))
        self.scan_table.setSortingEnabled(False)
        self.scan_table.setRowCount(len(result.items))

        for row, desktop_item in enumerate(result.items):
            values = (
                desktop_item.name,
                desktop_item.category,
                desktop_item.size_text,
                desktop_item.modified_text,
                str(desktop_item.parent_path),
            )
            for column, value in enumerate(values):
                table_item = QTableWidgetItem(value)
                table_item.setToolTip(str(desktop_item.path))
                if column == 2:
                    table_item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.scan_table.setItem(row, column, table_item)

        self.scan_table.setSortingEnabled(True)
        self.scan_table.sortItems(0, Qt.SortOrder.AscendingOrder)

        details = [
            f"桌面：{result.desktop_path}",
            f"显示 {len(result.items)} 项",
            f"安全跳过 {result.skipped_total} 项",
        ]
        if result.issues:
            details.append(f"读取失败 {len(result.issues)} 项")
        self.scan_status.setText("  ·  ".join(details))

    def update_rule_statistics(self, rule_count: int, matching_count: int) -> None:
        """更新规则数量和当前扫描结果中的可整理项目数量。"""
        self.rule_count_card.set_value(rule_count)
        self.organizable_count_card.set_value(matching_count)


class RulesPage(QWidget):
    """规则列表页，提供新增、编辑和删除入口。"""

    def __init__(self, action_handler: Callable[[str], None], parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 32)
        root.setSpacing(20)

        header_row = QHBoxLayout()
        header_row.addWidget(PageHeader("规则管理", "创建扩展名、文件类型或文件夹匹配规则。"))
        header_row.addStretch()
        add_button = QPushButton("新增规则")
        add_button.setObjectName("primaryButton")
        add_button.clicked.connect(lambda: action_handler("新增规则"))
        header_row.addWidget(add_button)
        root.addLayout(header_row)

        toolbar = QHBoxLayout()
        self.edit_button = QPushButton("编辑规则")
        self.edit_button.setObjectName("secondaryButton")
        self.edit_button.setEnabled(False)
        self.edit_button.clicked.connect(lambda: action_handler("编辑规则"))
        self.delete_button = QPushButton("删除规则")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.setEnabled(False)
        self.delete_button.clicked.connect(lambda: action_handler("删除规则"))
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.delete_button)
        toolbar.addStretch()
        root.addLayout(toolbar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["规则", "状态", "匹配方式", "匹配内容", "目标路径"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._update_action_state)
        self.table.cellDoubleClicked.connect(lambda _row, _column: action_handler("编辑规则"))
        root.addWidget(self.table, 1)

        self.empty_hint = QLabel("当前还没有整理规则。点击“新增规则”开始配置。")
        self.empty_hint.setObjectName("mutedText")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_hint)

    def set_rules(self, rules: list[OrganizingRule]) -> None:
        """刷新规则列表，并把稳定 ID 存入首列。"""
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rules))
        for row, rule in enumerate(rules):
            values = (
                rule.name,
                "启用" if rule.enabled else "停用",
                rule.match_type.label,
                rule.match_summary,
                rule.target,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(rule.target if column == 4 else value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, rule.id)
                if column == 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, column, item)
        self.table.setSortingEnabled(True)
        self.table.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.table.clearSelection()
        self.empty_hint.setVisible(not rules)
        self._update_action_state()

    def selected_rule_id(self) -> str | None:
        """返回当前选中规则的稳定 ID。"""
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.table.item(rows[0].row(), 0)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _update_action_state(self) -> None:
        has_selection = self.selected_rule_id() is not None
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)


class HistoryPage(QWidget):
    """显示持久化整理记录，并提供最近一次整理撤销入口。"""

    def __init__(self, action_handler: Callable[[str], None], parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 32)
        root.setSpacing(20)

        header_row = QHBoxLayout()
        header_row.addWidget(PageHeader("整理记录", "查看每次整理结果，并恢复最近一次操作。"))
        header_row.addStretch()
        self.undo_button = QPushButton("撤销最近整理")
        self.undo_button.setObjectName("secondaryButton")
        self.undo_button.setEnabled(False)
        self.undo_button.clicked.connect(lambda: action_handler("撤销整理"))
        header_row.addWidget(self.undo_button)
        root.addLayout(header_row)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["时间", "文件", "原位置", "移动到", "状态"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSortingEnabled(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        history_header = self.table.horizontalHeader()
        history_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        history_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        history_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        history_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        history_header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.table, 1)

        self.empty_hint = QLabel("暂无整理记录。完成第一次整理后，记录会显示在这里。")
        self.empty_hint.setObjectName("mutedText")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_hint)

    def set_history(self, batches: list[HistoryBatch]) -> None:
        """把历史批次展开成逐文件记录。"""
        rows = [
            (batch, move)
            for batch in reversed(batches)
            for move in reversed(batch.moves)
        ]
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for row, (batch, move) in enumerate(rows):
            values = (
                batch.completed_at.strftime("%Y-%m-%d %H:%M:%S"),
                move.source.name,
                str(move.source),
                str(move.destination),
                move.status_text,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row, column, item)
        self.table.setSortingEnabled(True)
        self.table.sortItems(0, Qt.SortOrder.DescendingOrder)
        self.empty_hint.setVisible(not rows)
        self.undo_button.setEnabled(any(batch.undoable_count for batch in batches))


class SettingsPage(QWidget):
    """冲突策略、自动整理、托盘和资源管理器集成设置。"""

    def __init__(self, action_handler: Callable[[str], None], parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 28)
        root.setSpacing(18)
        root.addWidget(PageHeader("设置", "调整整理策略、后台计划与 Windows 集成。"))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        content = QWidget()
        content.setObjectName("settingsContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 4, 0)
        content_layout.setSpacing(14)

        conflict_card = QFrame()
        conflict_card.setObjectName("settingCard")
        conflict_layout = QHBoxLayout(conflict_card)
        conflict_layout.setContentsMargins(22, 18, 22, 18)
        conflict_text = QVBoxLayout()
        conflict_title = QLabel("同名文件处理")
        conflict_title.setObjectName("sectionTitle")
        conflict_hint = QLabel("预览和自动整理默认使用的冲突策略。")
        conflict_hint.setObjectName("mutedText")
        conflict_text.addWidget(conflict_title)
        conflict_text.addWidget(conflict_hint)
        self.conflict_box = QComboBox()
        for policy in ConflictPolicy:
            self.conflict_box.addItem(policy.label, policy.value)
        self.conflict_box.setMinimumWidth(210)
        conflict_layout.addLayout(conflict_text)
        conflict_layout.addStretch()
        conflict_layout.addWidget(self.conflict_box)
        content_layout.addWidget(conflict_card)

        schedule_card = QFrame()
        schedule_card.setObjectName("settingCard")
        schedule_layout = QHBoxLayout(schedule_card)
        schedule_layout.setContentsMargins(22, 18, 22, 18)
        schedule_text = QVBoxLayout()
        schedule_title = QLabel("每天自动整理")
        schedule_title.setObjectName("sectionTitle")
        schedule_hint = QLabel("应用运行或驻留托盘时按计划执行；到点不再逐项确认。")
        schedule_hint.setObjectName("mutedText")
        schedule_text.addWidget(schedule_title)
        schedule_text.addWidget(schedule_hint)
        self.schedule_check = QCheckBox("启用")
        self.schedule_time = QTimeEdit(QTime(22, 0))
        self.schedule_time.setDisplayFormat("HH:mm")
        self.schedule_check.toggled.connect(self.schedule_time.setEnabled)
        schedule_layout.addLayout(schedule_text)
        schedule_layout.addStretch()
        schedule_layout.addWidget(self.schedule_check)
        schedule_layout.addWidget(self.schedule_time)
        content_layout.addWidget(schedule_card)

        tray_card = QFrame()
        tray_card.setObjectName("settingCard")
        tray_layout = QHBoxLayout(tray_card)
        tray_layout.setContentsMargins(22, 18, 22, 18)
        tray_text = QVBoxLayout()
        tray_title = QLabel("系统托盘后台运行")
        tray_title.setObjectName("sectionTitle")
        tray_hint = QLabel("关闭主窗口时隐藏到托盘，让每日自动整理继续运行。")
        tray_hint.setObjectName("mutedText")
        tray_text.addWidget(tray_title)
        tray_text.addWidget(tray_hint)
        self.tray_check = QCheckBox("关闭时最小化到托盘")
        tray_layout.addLayout(tray_text)
        tray_layout.addStretch()
        tray_layout.addWidget(self.tray_check)
        content_layout.addWidget(tray_card)

        context_card = QFrame()
        context_card.setObjectName("settingCard")
        context_layout = QHBoxLayout(context_card)
        context_layout.setContentsMargins(22, 18, 22, 18)
        context_text = QVBoxLayout()
        context_title = QLabel("桌面右键菜单")
        context_title.setObjectName("sectionTitle")
        self.context_hint = QLabel("添加“使用 Desktop Organizer 整理”，仅影响当前用户。")
        self.context_hint.setObjectName("mutedText")
        context_text.addWidget(context_title)
        context_text.addWidget(self.context_hint)
        self.install_context_button = QPushButton("安装")
        self.install_context_button.setObjectName("secondaryButton")
        self.install_context_button.clicked.connect(
            lambda: action_handler("安装右键菜单")
        )
        self.remove_context_button = QPushButton("移除")
        self.remove_context_button.setObjectName("secondaryButton")
        self.remove_context_button.clicked.connect(
            lambda: action_handler("移除右键菜单")
        )
        context_layout.addLayout(context_text)
        context_layout.addStretch()
        context_layout.addWidget(self.install_context_button)
        context_layout.addWidget(self.remove_context_button)
        content_layout.addWidget(context_card)

        save_button = QPushButton("保存设置")
        save_button.setObjectName("primaryButton")
        save_button.clicked.connect(lambda: action_handler("保存设置"))
        button_row = QHBoxLayout()
        button_row.addStretch()
        button_row.addWidget(save_button)
        content_layout.addLayout(button_row)
        content_layout.addStretch()
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def load_settings(self, settings: AppSettings) -> None:
        policy_index = self.conflict_box.findData(settings.conflict_policy.value)
        self.conflict_box.setCurrentIndex(max(0, policy_index))
        self.schedule_check.setChecked(settings.auto_organize_enabled)
        self.schedule_time.setTime(QTime.fromString(settings.auto_organize_time, "HH:mm"))
        self.schedule_time.setEnabled(settings.auto_organize_enabled)
        self.tray_check.setChecked(settings.minimize_to_tray)

    def build_settings(self, previous: AppSettings) -> AppSettings:
        return AppSettings(
            conflict_policy=self.conflict_policy(),
            auto_organize_enabled=self.schedule_check.isChecked(),
            auto_organize_time=self.schedule_time.time().toString("HH:mm"),
            minimize_to_tray=self.tray_check.isChecked(),
            last_auto_run_date=previous.last_auto_run_date,
        )

    def conflict_policy(self) -> ConflictPolicy:
        return ConflictPolicy(self.conflict_box.currentData())

    def set_context_menu_state(self, installed: bool) -> None:
        self.install_context_button.setEnabled(not installed)
        self.remove_context_button.setEnabled(installed)
        self.context_hint.setText(
            "右键菜单已安装，仅影响当前用户。"
            if installed
            else "添加“使用 Desktop Organizer 整理”，仅影响当前用户。"
        )


class MainWindow(QMainWindow):
    """应用主窗口，负责导航和页面容器。"""

    PAGE_DEFINITIONS = (
        ("首页", "⌂"),
        ("规则管理", "▦"),
        ("整理记录", "↺"),
        ("设置", "⚙"),
    )

    def __init__(self, app_paths: AppPaths | None = None) -> None:
        super().__init__()
        self.app_paths = app_paths or AppPaths.create()
        self.app_paths.initialize()
        self.setWindowTitle("Desktop Organizer - 桌面整理助手")
        self.setMinimumSize(980, 650)
        self.resize(1180, 760)
        self.setStyleSheet(APP_STYLE)
        if self.app_paths.icon_ico.is_file():
            self.setWindowIcon(QIcon(str(self.app_paths.icon_ico)))

        self.scanner = DesktopScanner()
        self.organizer = FileOrganizer(backup_root=self.app_paths.backup_root)
        self.last_scan_result: ScanResult | None = None
        self.last_execution_report: ExecutionReport | None = None
        self.is_organizing = False
        self.allow_exit = False
        self._tray_notice_shown = False
        self.tray_icon: QSystemTrayIcon | None = None

        self.settings_repository = SettingsRepository(self.app_paths.settings_path)
        self.settings_load_error: str | None = None
        try:
            self.settings = self.settings_repository.load()
        except SettingsStorageError as exc:
            self.settings = AppSettings()
            self.settings_load_error = str(exc)

        self.history_repository = HistoryRepository(self.app_paths.history_path)
        self.history_manager = HistoryManager(
            self.history_repository,
            backup_root=self.organizer.backup_root,
        )
        self.history_load_error: str | None = None
        try:
            self.history = self.history_repository.load()
        except HistoryStorageError as exc:
            self.history = []
            self.history_load_error = str(exc)
        self.rule_repository = RuleRepository(self.app_paths.rules_path)
        self.rule_load_error: str | None = None
        try:
            self.rules = self.rule_repository.load()
        except RuleStorageError as exc:
            self.rules = []
            self.rule_load_error = str(exc)
        self.nav_buttons: list[QPushButton] = []
        self.pages = QStackedWidget()
        self._build_ui()
        self.settings_page.load_settings(self.settings)
        self.settings_page.set_context_menu_state(is_context_menu_installed())
        self._refresh_rule_views()
        self._refresh_history_view()
        self._setup_system_tray()
        self.auto_timer = QTimer(self)
        self.auto_timer.setInterval(30_000)
        self.auto_timer.timeout.connect(self._check_auto_schedule)
        self.auto_timer.start()
        self.statusBar().showMessage("正在自动扫描桌面……")
        QTimer.singleShot(0, lambda: self._scan_desktop(show_error_dialog=False))
        if self.rule_load_error:
            QTimer.singleShot(0, self._show_rule_load_error)
        if self.history_load_error:
            QTimer.singleShot(0, self._show_history_load_error)
        if self.settings_load_error:
            QTimer.singleShot(0, self._show_settings_load_error)
        QTimer.singleShot(1000, self._check_auto_schedule)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._create_sidebar())
        layout.addWidget(self.pages, 1)

        self.home_page = HomePage(self._handle_action)
        self.pages.addWidget(self.home_page)
        self.rules_page = RulesPage(self._handle_rule_action)
        self.pages.addWidget(self.rules_page)
        self.history_page = HistoryPage(self._handle_history_action)
        self.pages.addWidget(self.history_page)
        self.settings_page = SettingsPage(self._handle_settings_action)
        self.pages.addWidget(self.settings_page)

        self._switch_page(0)

    def _create_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(226)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 25, 18, 20)
        layout.setSpacing(8)

        brand = QVBoxLayout()
        brand.setSpacing(3)
        brand_title = QLabel("Desktop Organizer")
        brand_title.setObjectName("brandTitle")
        brand_subtitle = QLabel("桌面整理助手")
        brand_subtitle.setObjectName("brandSubtitle")
        brand.addWidget(brand_title)
        brand.addWidget(brand_subtitle)
        layout.addLayout(brand)
        layout.addSpacing(28)

        for index, (title, icon) in enumerate(self.PAGE_DEFINITIONS):
            button = QPushButton(f"{icon}   {title}")
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, page=index: self._switch_page(page))
            layout.addWidget(button)
            self.nav_buttons.append(button)

        layout.addStretch()
        version = QLabel("版本 1.0.0 · 正式版")
        version.setObjectName("sidebarVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)
        return sidebar

    def _switch_page(self, index: int) -> None:
        """切换内容页并同步导航按钮状态。"""
        self.pages.setCurrentIndex(index)
        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)
        page_name = self.PAGE_DEFINITIONS[index][0]
        self.statusBar().showMessage(f"当前页面：{page_name}", 2500)

    def _show_stage_notice(self, action: str) -> None:
        """对未知操作给出统一反馈。"""
        QMessageBox.information(
            self,
            "提示",
            f"暂时无法执行“{action}”。",
        )

    def _handle_action(self, action: str) -> None:
        """分派首页操作。"""
        if action == "扫描桌面":
            self._scan_desktop(show_error_dialog=True)
            return
        if action == "开始整理":
            self._start_organizing()
            return
        self._show_stage_notice(action)

    def _start_organizing(self) -> None:
        """重新扫描、展示预览，并在用户确认后执行移动。"""
        if self.is_organizing:
            self.statusBar().showMessage("已有整理任务正在进行。", 4000)
            return
        self.is_organizing = True
        try:
            self._run_interactive_organizing()
        finally:
            self.is_organizing = False

    def _run_interactive_organizing(self) -> None:
        """执行需要预览确认的交互式整理流程。"""
        if not self.rules:
            QMessageBox.information(
                self,
                "尚未设置规则",
                "请先在“规则管理”页面创建至少一条整理规则。",
            )
            return

        # 预览前始终重新扫描，避免使用已经过期的文件列表。
        self._scan_desktop(show_error_dialog=True)
        if self.last_scan_result is None:
            return
        preview = self.organizer.build_preview(self.last_scan_result, self.rules)
        if not preview.plans:
            QMessageBox.information(
                self,
                "没有可整理项目",
                "当前桌面项目没有命中任何已启用规则。",
            )
            return

        dialog = PreviewDialog(
            preview,
            default_policy=self.settings_page.conflict_policy(),
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.statusBar().showMessage("已取消整理，未移动任何文件。", 4000)
            return

        progress = QProgressDialog(
            "准备移动文件……",
            "取消剩余任务",
            0,
            len(preview.plans),
            self,
        )
        progress.setWindowTitle("正在整理桌面")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()

        def update_progress(current: int, total: int, source) -> None:
            progress.setMaximum(total)
            progress.setValue(current)
            if source.name:
                progress.setLabelText(f"正在处理：{source.name}")
            QApplication.processEvents()

        report = self.organizer.execute(
            preview,
            dialog.conflict_policy,
            progress_callback=update_progress,
            cancel_callback=progress.wasCanceled,
        )
        self.last_execution_report = report
        progress.close()
        history_error = self._record_execution(report, preview.desktop_path)
        self._show_execution_report(report, history_error)
        self._scan_desktop(show_error_dialog=False)

    def request_organize(self) -> None:
        """供启动参数和托盘菜单调用的一键整理入口。"""
        self._show_from_tray()
        self._start_organizing()

    def _record_execution(
        self,
        report: ExecutionReport,
        desktop_path,
    ) -> str | None:
        """保存成功移动项并刷新历史页面，失败时返回错误文本。"""
        if not report.moved_count:
            return None
        try:
            self.history_repository.record_execution(report, desktop_path)
            self.history = self.history_repository.load()
            self._refresh_history_view()
        except HistoryStorageError as exc:
            return str(exc)
        return None

    def _check_auto_schedule(self) -> None:
        """定时检查每日计划；标记当天后再运行，避免重复整理。"""
        now = datetime.now()
        if (
            self.is_organizing
            or not self.rules
            or QApplication.activeModalWidget() is not None
            or not is_auto_run_due(self.settings, now)
        ):
            return

        updated_settings = replace(
            self.settings,
            last_auto_run_date=now.date().isoformat(),
        )
        try:
            self.settings_repository.save(updated_settings)
        except SettingsStorageError as exc:
            self._notify_user(f"自动整理未启动：无法保存运行状态。\n{exc}")
            return
        self.settings = updated_settings
        self._run_automatic_organizing()

    def _run_automatic_organizing(self) -> None:
        """无弹窗执行用户已启用的每日自动整理。"""
        if self.is_organizing:
            return
        self.is_organizing = True
        try:
            try:
                scan_result = self.scanner.scan()
            except DesktopScanError as exc:
                self._notify_user(f"自动整理扫描失败：{exc}")
                return

            self.last_scan_result = scan_result
            self.home_page.apply_scan_result(scan_result)
            self._update_rule_statistics()
            preview = self.organizer.build_preview(scan_result, self.rules)
            if not preview.plans:
                self._notify_user("自动整理已检查桌面，没有项目命中规则。")
                return

            report = self.organizer.execute(preview, self.settings.conflict_policy)
            self.last_execution_report = report
            history_error = self._record_execution(report, preview.desktop_path)
            summary = (
                f"自动整理完成：移动 {report.moved_count} 项，"
                f"跳过 {report.skipped_count} 项，失败 {report.failed_count} 项。"
            )
            if history_error:
                summary += " 历史记录保存失败。"
            self._notify_user(summary)
            self._scan_desktop(show_error_dialog=False)
        finally:
            self.is_organizing = False

    def _handle_settings_action(self, action: str) -> None:
        """保存设置，或按用户明确操作管理当前用户的右键菜单。"""
        if action == "保存设置":
            try:
                settings = self.settings_page.build_settings(self.settings)
            except (SettingsStorageError, ValueError) as exc:
                QMessageBox.warning(self, "设置保存失败", str(exc))
                return
            if settings.auto_organize_enabled and not self.settings.auto_organize_enabled:
                answer = QMessageBox.question(
                    self,
                    "启用每日自动整理",
                    "到达计划时间后，应用会直接按已启用规则和当前冲突策略移动文件，"
                    "不会再次显示整理预览。所有成功移动仍会写入历史并可撤销。\n\n"
                    "确定启用吗？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    self.settings_page.load_settings(self.settings)
                    return
            try:
                self.settings_repository.save(settings)
            except SettingsStorageError as exc:
                QMessageBox.warning(self, "设置保存失败", str(exc))
                return
            self.settings = settings
            self.statusBar().showMessage("设置已保存。", 4000)
            if settings.auto_organize_enabled:
                QTimer.singleShot(0, self._check_auto_schedule)
            return

        if action == "安装右键菜单":
            try:
                icon_path = self.app_paths.icon_ico
                install_context_menu(icon_path if icon_path.is_file() else None)
            except ContextMenuError as exc:
                QMessageBox.warning(self, "安装右键菜单失败", str(exc))
                return
            self.settings_page.set_context_menu_state(True)
            QMessageBox.information(
                self,
                "安装完成",
                "已为当前 Windows 用户添加桌面背景右键菜单。",
            )
            return

        if action == "移除右键菜单":
            try:
                uninstall_context_menu()
            except ContextMenuError as exc:
                QMessageBox.warning(self, "移除右键菜单失败", str(exc))
                return
            self.settings_page.set_context_menu_state(False)
            self.statusBar().showMessage("桌面右键菜单已移除。", 4000)
            return

        self._show_stage_notice(action)

    def _setup_system_tray(self) -> None:
        """创建 Windows 托盘入口，让自动整理可在后台继续运行。"""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.settings_page.tray_check.setEnabled(False)
            self.settings_page.tray_check.setToolTip("当前系统环境不支持托盘图标。")
            return

        icon = self.windowIcon()
        if icon.isNull() and self.app_paths.icon_png.is_file():
            icon = QIcon(str(self.app_paths.icon_png))
        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip("Desktop Organizer 桌面整理助手")

        menu = QMenu(self)
        open_action = QAction("打开 Desktop Organizer", menu)
        open_action.triggered.connect(self._show_from_tray)
        organize_action = QAction("立即整理", menu)
        organize_action.triggered.connect(self.request_organize)
        exit_action = QAction("退出", menu)
        exit_action.triggered.connect(self._quit_application)
        menu.addAction(open_action)
        menu.addAction(organize_action)
        menu.addSeparator()
        menu.addAction(exit_action)
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._handle_tray_activation)
        self.tray_icon.show()

        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(False)

    def _handle_tray_activation(
        self,
        reason: QSystemTrayIcon.ActivationReason,
    ) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _notify_user(self, message: str) -> None:
        """优先使用托盘通知，同时在状态栏保留摘要。"""
        self.statusBar().showMessage(message.replace("\n", " "), 8000)
        if self.tray_icon is not None and self.tray_icon.isVisible():
            self.tray_icon.showMessage(
                "Desktop Organizer",
                message,
                QSystemTrayIcon.MessageIcon.Information,
                6000,
            )

    def _quit_application(self) -> None:
        self.allow_exit = True
        if self.tray_icon is not None:
            self.tray_icon.hide()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt API
        """按设置隐藏到托盘；未启用托盘模式时真正退出。"""
        if (
            not self.allow_exit
            and self.settings.minimize_to_tray
            and self.tray_icon is not None
            and self.tray_icon.isVisible()
        ):
            event.ignore()
            self.hide()
            if not self._tray_notice_shown:
                self._tray_notice_shown = True
                self._notify_user("应用仍在托盘运行，可继续执行每日自动整理。")
            return
        event.accept()
        self._quit_application()

    def _show_execution_report(
        self,
        report: ExecutionReport,
        history_error: str | None = None,
    ) -> None:
        """汇总成功、跳过和失败数量，并显示少量失败详情。"""
        lines = [
            f"成功移动：{report.moved_count} 项",
            f"跳过：{report.skipped_count} 项",
            f"失败：{report.failed_count} 项",
        ]
        if report.cancelled:
            lines.append(f"用户取消后未处理：{report.unprocessed_count} 项")
        backup_count = sum(result.backup_path is not None for result in report.results)
        if backup_count:
            lines.append(f"已保留覆盖备份：{backup_count} 项")
        if history_error:
            lines.extend(
                (
                    "",
                    "警告：文件已经移动，但历史记录保存失败。",
                    history_error,
                )
            )

        failures = [
            result for result in report.results if result.status is MoveStatus.FAILED
        ]
        if failures:
            lines.append("")
            lines.append("失败详情：")
            lines.extend(
                f"• {result.source.name}：{result.message}" for result in failures[:5]
            )
            if len(failures) > 5:
                lines.append(f"• 另有 {len(failures) - 5} 项失败")

        message = "\n".join(lines)
        if report.failed_count or report.cancelled or history_error:
            QMessageBox.warning(self, "整理完成", message)
        else:
            QMessageBox.information(self, "整理完成", message)
        self.statusBar().showMessage(
            f"整理完成：移动 {report.moved_count} 项，跳过 {report.skipped_count} 项，失败 {report.failed_count} 项",
            7000,
        )

    def _handle_history_action(self, action: str) -> None:
        """撤销最近一个仍包含未恢复项目的整理批次。"""
        if action != "撤销整理":
            self._show_stage_notice(action)
            return
        latest = self.history_manager.latest_undoable(self.history)
        if latest is None:
            QMessageBox.information(self, "没有可撤销记录", "当前没有可撤销的整理记录。")
            return

        answer = QMessageBox.question(
            self,
            "撤销最近整理",
            f"将尝试恢复 {latest.undoable_count} 个项目。\n\n"
            f"整理时间：{latest.completed_at.strftime('%Y-%m-%d %H:%M:%S')}\n"
            "如果桌面已出现同名项目，恢复文件会自动重命名，不会覆盖现有内容。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            report = self.history_manager.undo_latest()
            self.history = self.history_repository.load()
        except NoUndoAvailableError as exc:
            QMessageBox.information(self, "无法撤销", str(exc))
            return
        except HistoryStorageError as exc:
            QMessageBox.warning(self, "撤销记录保存失败", str(exc))
            return

        self._refresh_history_view()
        self._show_undo_report(report)
        self._scan_desktop(show_error_dialog=False)

    def _show_undo_report(self, report: UndoReport) -> None:
        lines = [
            f"成功恢复：{report.restored_count} 项",
            f"部分恢复：{report.partial_count} 项",
            f"失败：{report.failed_count} 项",
        ]
        if report.batch_complete:
            lines.append("最近一次整理已全部撤销。")

        problem_results = [
            result
            for result in report.results
            if result.status in (UndoStatus.PARTIAL, UndoStatus.FAILED)
        ]
        if problem_results:
            lines.extend(("", "需要处理："))
            lines.extend(
                f"• {result.source.name}：{result.message}"
                for result in problem_results[:5]
            )
            if len(problem_results) > 5:
                lines.append(f"• 另有 {len(problem_results) - 5} 项")

        message = "\n".join(lines)
        if problem_results:
            QMessageBox.warning(self, "撤销完成", message)
        else:
            QMessageBox.information(self, "撤销完成", message)
        self.statusBar().showMessage(
            f"撤销完成：恢复 {report.restored_count} 项，失败 {report.failed_count} 项",
            7000,
        )

    def _handle_rule_action(self, action: str) -> None:
        """新增、编辑或删除规则，并在成功后立即刷新界面。"""
        if action == "新增规则":
            dialog = RuleDialog(parent=self)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_rule is None:
                return
            try:
                self.rules = self.rule_repository.add(dialog.result_rule)
            except (RuleStorageError, RuleValidationError) as exc:
                self._show_rule_storage_error(exc)
                return
            self._refresh_rule_views()
            self.statusBar().showMessage(f"已新增规则：{dialog.result_rule.name}", 4000)
            return

        selected_rule = self._selected_rule()
        if selected_rule is None:
            QMessageBox.information(self, "请选择规则", "请先在规则列表中选择一条规则。")
            return

        if action == "编辑规则":
            dialog = RuleDialog(selected_rule, self)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_rule is None:
                return
            try:
                self.rules = self.rule_repository.update(dialog.result_rule)
            except (RuleStorageError, RuleValidationError, RuleNotFoundError) as exc:
                self._show_rule_storage_error(exc)
                return
            self._refresh_rule_views()
            self.statusBar().showMessage(f"已更新规则：{dialog.result_rule.name}", 4000)
            return

        if action == "删除规则":
            answer = QMessageBox.question(
                self,
                "删除规则",
                f"确定删除规则“{selected_rule.name}”吗？\n\n这不会删除或移动任何文件。",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                self.rules = self.rule_repository.delete(selected_rule.id)
            except (RuleStorageError, RuleValidationError, RuleNotFoundError) as exc:
                self._show_rule_storage_error(exc)
                return
            self._refresh_rule_views()
            self.statusBar().showMessage(f"已删除规则：{selected_rule.name}", 4000)

    def _selected_rule(self) -> OrganizingRule | None:
        rule_id = self.rules_page.selected_rule_id()
        return next((rule for rule in self.rules if rule.id == rule_id), None)

    def _refresh_rule_views(self) -> None:
        self.rules_page.set_rules(self.rules)
        self._update_rule_statistics()

    def _refresh_history_view(self) -> None:
        self.history_page.set_history(self.history)

    def _update_rule_statistics(self) -> None:
        matching_count = 0
        if self.last_scan_result is not None:
            matching_count = sum(
                1
                for item in self.last_scan_result.items
                if any(rule.matches(item) for rule in self.rules)
            )
        self.home_page.update_rule_statistics(len(self.rules), matching_count)

    def _show_rule_load_error(self) -> None:
        if self.rule_load_error:
            QMessageBox.warning(
                self,
                "规则配置读取失败",
                self.rule_load_error + "\n\n为避免覆盖原配置，当前未加载任何规则。",
            )

    def _show_history_load_error(self) -> None:
        if self.history_load_error:
            QMessageBox.warning(
                self,
                "整理历史读取失败",
                self.history_load_error + "\n\n为避免覆盖原记录，当前未加载整理历史。",
            )

    def _show_settings_load_error(self) -> None:
        if self.settings_load_error:
            QMessageBox.warning(
                self,
                "应用设置读取失败",
                self.settings_load_error + "\n\n当前使用默认设置，原文件不会被自动覆盖。",
            )

    def _show_rule_storage_error(self, error: Exception) -> None:
        QMessageBox.warning(self, "规则保存失败", str(error))

    def _scan_desktop(self, show_error_dialog: bool) -> None:
        """执行一次只读扫描并刷新首页。"""
        self.home_page.set_scan_busy(True)
        self.statusBar().showMessage("正在扫描桌面……")
        try:
            result = self.scanner.scan()
        except DesktopScanError as exc:
            message = str(exc)
            self.last_scan_result = None
            self.home_page.show_scan_error(message)
            self._update_rule_statistics()
            self.statusBar().showMessage("桌面扫描失败")
            if show_error_dialog:
                QMessageBox.warning(self, "扫描失败", message)
        else:
            self.last_scan_result = result
            self.home_page.apply_scan_result(result)
            self._update_rule_statistics()
            issue_note = f"，{len(result.issues)} 项读取失败" if result.issues else ""
            self.statusBar().showMessage(
                f"扫描完成：显示 {len(result.items)} 项{issue_note}", 5000
            )
        finally:
            self.home_page.set_scan_busy(False)
