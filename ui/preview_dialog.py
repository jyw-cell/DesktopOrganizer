"""整理预览与冲突策略确认对话框。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.organizer import (
    ConflictPolicy,
    OrganizationPreview,
    PlanStatus,
    find_available_destination,
)


class PreviewDialog(QDialog):
    """展示所有计划，不在用户确认前执行任何文件操作。"""

    def __init__(
        self,
        preview: OrganizationPreview,
        default_policy: ConflictPolicy = ConflictPolicy.AUTO_RENAME,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.preview = preview
        self.setWindowTitle("整理预览")
        self.setModal(True)
        self.resize(1080, 650)
        self.setMinimumSize(900, 560)
        self._build_ui(default_policy)
        self._refresh_preview()

    @property
    def conflict_policy(self) -> ConflictPolicy:
        return ConflictPolicy(self.policy_combo.currentData())

    def _build_ui(self, default_policy: ConflictPolicy) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(16)

        title = QLabel("确认本次整理")
        title.setObjectName("dialogTitle")
        subtitle = QLabel("请检查每个项目的原路径、目标路径和操作。确认前不会移动文件。")
        subtitle.setObjectName("mutedText")
        root.addWidget(title)
        root.addWidget(subtitle)

        toolbar = QHBoxLayout()
        policy_label = QLabel("同名文件处理：")
        self.policy_combo = QComboBox()
        for policy in ConflictPolicy:
            self.policy_combo.addItem(policy.label, policy.value)
        policy_index = self.policy_combo.findData(default_policy.value)
        self.policy_combo.setCurrentIndex(max(0, policy_index))
        self.policy_combo.currentIndexChanged.connect(self._refresh_preview)
        toolbar.addWidget(policy_label)
        toolbar.addWidget(self.policy_combo)
        toolbar.addStretch()
        self.summary_label = QLabel()
        self.summary_label.setObjectName("scanSummary")
        toolbar.addWidget(self.summary_label)
        root.addLayout(toolbar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["文件", "原路径", "目标路径", "匹配规则", "操作"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.table, 1)

        safety_note = QLabel(
            "安全提示：目标目录失效或源文件发生变化时会跳过并报告。选择覆盖时，原同名项目会先移入本地备份目录。"
        )
        safety_note.setObjectName("mutedText")
        safety_note.setWordWrap(True)
        root.addWidget(safety_note)

        button_row = QHBoxLayout()
        button_row.addStretch()
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("secondaryButton")
        cancel_button.clicked.connect(self.reject)
        self.confirm_button = QPushButton("确认并移动")
        self.confirm_button.setObjectName("primaryButton")
        self.confirm_button.clicked.connect(self._confirm)
        button_row.addWidget(cancel_button)
        button_row.addWidget(self.confirm_button)
        root.addLayout(button_row)

    def _refresh_preview(self) -> None:
        policy = self.conflict_policy
        self.table.setRowCount(len(self.preview.plans))
        reserved: set[Path] = set()

        for row, plan in enumerate(self.preview.plans):
            display_destination = plan.desired_destination
            if (
                plan.status is PlanStatus.READY
                and plan.conflict_at_preview
                and policy is ConflictPolicy.AUTO_RENAME
            ):
                try:
                    display_destination = find_available_destination(
                        plan.desired_destination,
                        plan.is_directory,
                        reserved,
                    )
                except RuntimeError:
                    display_destination = plan.desired_destination
            if plan.can_execute(policy):
                reserved.add(display_destination)

            values = (
                plan.source.name,
                str(plan.source.parent),
                str(display_destination),
                plan.rule_name,
                plan.operation_text(policy),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 4:
                    if not plan.can_execute(policy):
                        item.setForeground(QBrush(QColor("#dc2626")))
                    elif plan.conflict_at_preview:
                        item.setForeground(QBrush(QColor("#b45309")))
                    else:
                        item.setForeground(QBrush(QColor("#15803d")))
                self.table.setItem(row, column, item)

        executable = self.preview.executable_count(policy)
        self.summary_label.setText(
            f"命中 {len(self.preview.plans)} 项  ·  可执行 {executable} 项  ·  "
            f"冲突 {self.preview.conflict_count} 项  ·  未匹配 {self.preview.unmatched_count} 项"
        )
        self.confirm_button.setEnabled(executable > 0)
        self.confirm_button.setText(f"确认移动 {executable} 项")

    def _confirm(self) -> None:
        if (
            self.conflict_policy is ConflictPolicy.OVERWRITE
            and self.preview.conflict_count
        ):
            answer = QMessageBox.warning(
                self,
                "确认覆盖",
                f"有 {self.preview.conflict_count} 个同名项目将被替换。\n\n"
                "原同名项目不会被删除，而会移入 Desktop Organizer 的本地备份目录。是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.accept()
