"""应用全局样式。颜色接近 Windows 11 的清爽浅色界面。"""

APP_STYLE = """
QMainWindow, QWidget#appRoot {
    background: #f5f7fb;
    color: #172033;
}

QDialog {
    background: #f8fafc;
    color: #172033;
}

QFrame#sidebar {
    background: #111827;
    border: none;
}

QLabel#brandTitle {
    color: #ffffff;
    font-size: 18px;
    font-weight: 700;
}

QLabel#brandSubtitle, QLabel#sidebarVersion {
    color: #94a3b8;
    font-size: 11px;
}

QPushButton#navButton {
    background: transparent;
    border: none;
    border-radius: 8px;
    color: #cbd5e1;
    font-size: 14px;
    padding: 11px 14px;
    text-align: left;
}

QPushButton#navButton:hover {
    background: #1f2937;
    color: #ffffff;
}

QPushButton#navButton:checked {
    background: #2563eb;
    color: #ffffff;
    font-weight: 600;
}

QLabel#pageTitle {
    color: #111827;
    font-size: 25px;
    font-weight: 700;
}

QLabel#pageSubtitle, QLabel#mutedText {
    color: #64748b;
    font-size: 12px;
}

QLabel#scanSummary {
    color: #334155;
    font-size: 12px;
    font-weight: 600;
}

QFrame#statCard, QFrame#contentCard, QFrame#settingCard {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 12px;
}

QLabel#statValue {
    color: #111827;
    font-size: 28px;
    font-weight: 700;
}

QLabel#statLabel {
    color: #64748b;
    font-size: 12px;
}

QLabel#sectionTitle {
    color: #111827;
    font-size: 16px;
    font-weight: 700;
}

QWidget#settingsContent, QScrollArea, QScrollArea > QWidget > QWidget {
    background: transparent;
}

QFrame#settingCard {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 10px;
}

QLabel#dialogTitle {
    color: #111827;
    font-size: 20px;
    font-weight: 700;
}

QPushButton#primaryButton {
    background: #2563eb;
    border: none;
    border-radius: 8px;
    color: #ffffff;
    font-size: 13px;
    font-weight: 600;
    padding: 10px 20px;
}

QPushButton#primaryButton:hover {
    background: #1d4ed8;
}

QPushButton#primaryButton:pressed {
    background: #1e40af;
}

QPushButton#primaryButton:disabled {
    background: #93c5fd;
    color: #eff6ff;
}

QPushButton#secondaryButton, QPushButton#dangerButton {
    background: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    color: #334155;
    font-size: 13px;
    padding: 9px 18px;
}

QPushButton#secondaryButton:hover {
    background: #f8fafc;
    border-color: #94a3b8;
}

QPushButton#secondaryButton:disabled {
    background: #f8fafc;
    border-color: #e5e7eb;
    color: #94a3b8;
}

QPushButton#dangerButton {
    color: #dc2626;
}

QPushButton#dangerButton:hover {
    background: #fef2f2;
    border-color: #fecaca;
}

QPushButton#dangerButton:disabled {
    background: #f8fafc;
    border-color: #e5e7eb;
    color: #cbd5e1;
}

QTableWidget {
    background: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    color: #334155;
    gridline-color: #eef2f7;
    selection-background-color: #dbeafe;
    selection-color: #1e3a8a;
}

QTableWidget::item {
    padding: 5px;
}

QHeaderView::section {
    background: #f8fafc;
    border: none;
    border-bottom: 1px solid #e5e7eb;
    color: #475569;
    font-weight: 600;
    padding: 10px;
}

QCheckBox {
    color: #334155;
    spacing: 9px;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
}

QComboBox, QTimeEdit, QLineEdit, QPlainTextEdit {
    background: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 7px;
    color: #334155;
    min-height: 34px;
    padding: 0 10px;
}

QPlainTextEdit {
    padding: 8px 10px;
}

QComboBox:focus, QTimeEdit:focus, QLineEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #2563eb;
}

QLineEdit:read-only {
    background: #f8fafc;
    color: #475569;
}

QStatusBar {
    background: #ffffff;
    border-top: 1px solid #e5e7eb;
    color: #64748b;
}

QToolTip {
    background: #111827;
    border: 1px solid #111827;
    color: #ffffff;
    padding: 5px;
}
"""
