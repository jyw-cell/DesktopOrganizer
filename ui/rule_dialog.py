"""新增和编辑整理规则的对话框。"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.rules import (
    MatchType,
    OrganizingRule,
    PRESET_FILE_TYPES,
    RuleValidationError,
)


class RuleDialog(QDialog):
    """收集一条规则所需字段，并在关闭前完成校验。"""

    def __init__(self, rule: OrganizingRule | None = None, parent=None) -> None:
        super().__init__(parent)
        self._existing_rule = rule
        self.result_rule: OrganizingRule | None = None
        self.setWindowTitle("编辑规则" if rule else "新增规则")
        self.setModal(True)
        self.setMinimumWidth(590)
        self._build_ui()
        if rule:
            self._load_rule(rule)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(18)

        title = QLabel("编辑整理规则" if self._existing_rule else "创建整理规则")
        title.setObjectName("dialogTitle")
        hint = QLabel("规则只负责判断文件应放到哪里；实际移动会在预览确认后进行。")
        hint.setObjectName("mutedText")
        hint.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(hint)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(14)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：图片文件")
        self.name_edit.setClearButtonEnabled(True)
        form.addRow("规则名称：", self.name_edit)

        self.match_type_combo = QComboBox()
        for match_type in MatchType:
            self.match_type_combo.addItem(match_type.label, match_type.value)
        self.match_type_combo.currentIndexChanged.connect(self._change_match_page)
        form.addRow("匹配方式：", self.match_type_combo)

        self.match_stack = QStackedWidget()
        self.match_stack.addWidget(self._create_extension_page())
        self.match_stack.addWidget(self._create_file_type_page())
        self.match_stack.addWidget(self._create_folder_name_page())
        self.match_stack.addWidget(self._create_keyword_page())
        form.addRow("匹配内容：", self.match_stack)

        target_widget = QWidget()
        target_layout = QHBoxLayout(target_widget)
        target_layout.setContentsMargins(0, 0, 0, 0)
        target_layout.setSpacing(8)
        self.target_edit = QLineEdit()
        self.target_edit.setReadOnly(True)
        self.target_edit.setPlaceholderText("请选择已存在的目标文件夹")
        browse_button = QPushButton("浏览…")
        browse_button.setObjectName("secondaryButton")
        browse_button.clicked.connect(self._browse_target)
        target_layout.addWidget(self.target_edit, 1)
        target_layout.addWidget(browse_button)
        form.addRow("目标文件夹：", target_widget)

        self.enabled_check = QCheckBox("启用此规则")
        self.enabled_check.setChecked(True)
        form.addRow("", self.enabled_check)
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_button.setText("保存规则")
        save_button.setObjectName("primaryButton")
        cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_button.setText("取消")
        cancel_button.setObjectName("secondaryButton")
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _create_extension_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.extensions_edit = QPlainTextEdit()
        self.extensions_edit.setPlaceholderText(".jpg, .jpeg, .png, .webp")
        self.extensions_edit.setMaximumHeight(82)
        extension_hint = QLabel("可使用逗号、空格、分号或换行分隔；英文点号可省略。")
        extension_hint.setObjectName("mutedText")
        extension_hint.setWordWrap(True)
        layout.addWidget(self.extensions_edit)
        layout.addWidget(extension_hint)
        return page

    def _create_file_type_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.file_type_combo = QComboBox()
        self.file_type_combo.addItems(PRESET_FILE_TYPES)
        type_hint = QLabel("预设会自动包含该类型的常用扩展名。")
        type_hint.setObjectName("mutedText")
        layout.addWidget(self.file_type_combo)
        layout.addWidget(type_hint)
        layout.addStretch()
        return page

    def _create_folder_name_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.folder_contains_edit = QLineEdit()
        self.folder_contains_edit.setPlaceholderText("例如：课程")
        folder_hint = QLabel("只匹配桌面第一层文件夹，名称比较不区分大小写。")
        folder_hint.setObjectName("mutedText")
        layout.addWidget(self.folder_contains_edit)
        layout.addWidget(folder_hint)
        layout.addStretch()
        return page

    def _create_keyword_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.keywords_edit = QPlainTextEdit()
        self.keywords_edit.setPlaceholderText("作业, 论文, 报告, 实验, 课程")
        self.keywords_edit.setMaximumHeight(82)
        keyword_hint = QLabel("文件名包含任意关键词即匹配；比较不区分大小写。")
        keyword_hint.setObjectName("mutedText")
        keyword_hint.setWordWrap(True)
        layout.addWidget(self.keywords_edit)
        layout.addWidget(keyword_hint)
        return page

    def _change_match_page(self, index: int) -> None:
        """匹配方式和输入区域的顺序保持一致。"""
        self.match_stack.setCurrentIndex(index)

    def _browse_target(self) -> None:
        current = self.target_edit.text().strip()
        start_path = current if current and Path(current).is_dir() else str(Path.home())
        selected = QFileDialog.getExistingDirectory(self, "选择目标文件夹", start_path)
        if selected:
            self.target_edit.setText(str(Path(selected)))

    def _load_rule(self, rule: OrganizingRule) -> None:
        self.name_edit.setText(rule.name)
        match_index = self.match_type_combo.findData(rule.match_type.value)
        self.match_type_combo.setCurrentIndex(max(0, match_index))
        self.extensions_edit.setPlainText("\n".join(rule.extensions))
        type_index = self.file_type_combo.findText(rule.file_type)
        if type_index >= 0:
            self.file_type_combo.setCurrentIndex(type_index)
        self.folder_contains_edit.setText(rule.folder_contains)
        self.keywords_edit.setPlainText("\n".join(rule.keywords))
        self.target_edit.setText(rule.target)
        self.enabled_check.setChecked(rule.enabled)

    def _build_rule(self) -> OrganizingRule:
        match_type = MatchType(self.match_type_combo.currentData())
        return OrganizingRule.create(
            rule_id=self._existing_rule.id if self._existing_rule else None,
            name=self.name_edit.text(),
            match_type=match_type,
            extensions=self.extensions_edit.toPlainText(),
            file_type=self.file_type_combo.currentText(),
            folder_contains=self.folder_contains_edit.text(),
            keywords=self.keywords_edit.toPlainText(),
            target=self.target_edit.text(),
            enabled=self.enabled_check.isChecked(),
        )

    def _validate_and_accept(self) -> None:
        try:
            rule = self._build_rule()
        except (RuleValidationError, ValueError) as exc:
            QMessageBox.warning(self, "规则不完整", str(exc))
            return

        if not Path(rule.target).is_dir():
            QMessageBox.warning(self, "目标文件夹不可用", "请选择一个当前存在的目标文件夹。")
            return
        self.result_rule = rule
        self.accept()
