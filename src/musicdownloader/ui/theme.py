"""Cohesive dark DJ-studio stylesheet for PySide6."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0f1117;
    color: #e6e9f0;
    font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e6e9f0;
}

/* Sidebar */
#Sidebar {
    background-color: #141720;
    border-right: 1px solid #242938;
}

#AppTitle {
    color: #f8fafc;
    font-size: 17px;
    font-weight: 700;
    letter-spacing: 0.2px;
}

#AppSubtitle {
    color: #7c879f;
    font-size: 11px;
}

QPushButton#NavButton {
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 10px 14px;
    text-align: left;
    color: #9aa5bc;
    font-weight: 600;
    font-size: 13px;
}

QPushButton#NavButton:hover {
    background-color: #1c212e;
    color: #e6e9f0;
}

QPushButton#NavButton:checked {
    background-color: #1e293b;
    color: #38bdf8;
    border-left: 3px solid #38bdf8;
}

/* Cards & panels */
QFrame#Card {
    background-color: #161a24;
    border: 1px solid #252b3b;
    border-radius: 10px;
}

QFrame#WarningBanner {
    background-color: #2c2112;
    border: 1px solid #854d0e;
    border-radius: 8px;
}

QLabel#SectionTitle {
    font-size: 20px;
    font-weight: 700;
    color: #f1f5f9;
}

QLabel#SectionSubtitle {
    font-size: 12px;
    color: #8b95ab;
}

QLabel#MutedLabel {
    color: #8b95ab;
    font-size: 12px;
}

QLabel#StatValue {
    font-size: 22px;
    font-weight: 700;
    color: #f8fafc;
}

QLabel#StatTitle {
    font-size: 11px;
    font-weight: 600;
    color: #8b95ab;
    text-transform: uppercase;
}

/* Buttons */
QPushButton {
    background-color: #222838;
    color: #e6e9f0;
    border: 1px solid #30384d;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #2b3347;
    border-color: #3d4863;
}

QPushButton:pressed {
    background-color: #1c212e;
}

QPushButton:disabled {
    background-color: #171b24;
    color: #555e73;
    border-color: #222733;
}

QPushButton#PrimaryButton {
    background-color: #0284c7;
    border-color: #0ea5e9;
    color: #ffffff;
}

QPushButton#PrimaryButton:hover {
    background-color: #0369a1;
}

QPushButton#PrimaryButton:disabled {
    background-color: #1e3a4c;
    border-color: #254b62;
    color: #7ea6bc;
}

QPushButton#SuccessButton {
    background-color: #059669;
    border-color: #10b981;
    color: #ffffff;
}

QPushButton#SuccessButton:hover {
    background-color: #047857;
}

QPushButton#DangerButton {
    background-color: #9f1239;
    border-color: #e11d48;
    color: #ffffff;
}

QPushButton#DangerButton:hover {
    background-color: #881337;
}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #10131b;
    border: 1px solid #2b3244;
    border-radius: 7px;
    padding: 6px 10px;
    color: #e6e9f0;
    selection-background-color: #0284c7;
}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #38bdf8;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #161a24;
    border: 1px solid #2b3244;
    selection-background-color: #0284c7;
    color: #e6e9f0;
}

/* Tables */
QTableWidget {
    background-color: #121620;
    alternate-background-color: #161b26;
    border: 1px solid #252b3b;
    border-radius: 8px;
    gridline-color: #1f2433;
    selection-background-color: #1d3557;
    selection-color: #f8fafc;
}

QHeaderView::section {
    background-color: #1a1f2c;
    color: #a9b4cb;
    font-weight: 700;
    font-size: 12px;
    padding: 7px 8px;
    border: none;
    border-right: 1px solid #252b3b;
    border-bottom: 1px solid #252b3b;
}

QTableCornerButton::section {
    background-color: #1a1f2c;
    border: none;
}

/* Progress bars */
QProgressBar {
    background-color: #1e2433;
    border: none;
    border-radius: 5px;
    text-align: center;
    color: #f8fafc;
    font-size: 11px;
    font-weight: 600;
    min-height: 16px;
}

QProgressBar::chunk {
    background-color: #0ea5e9;
    border-radius: 5px;
}

/* Checkboxes */
QCheckBox {
    spacing: 8px;
    color: #d4dae6;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #39425a;
    background-color: #10131b;
}

QCheckBox::indicator:checked {
    background-color: #0ea5e9;
    border-color: #38bdf8;
}

/* Group box */
QGroupBox {
    background-color: #161a24;
    border: 1px solid #252b3b;
    border-radius: 10px;
    margin-top: 10px;
    padding: 14px 12px 12px 12px;
    font-weight: 700;
    color: #cbd5e1;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #38bdf8;
}

/* Tabs & scrollbars */
QTabWidget::pane {
    border: 1px solid #252b3b;
    border-radius: 8px;
    background-color: #161a24;
}

QTabBar::tab {
    background-color: #121620;
    color: #8b95ab;
    padding: 8px 16px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #161a24;
    color: #38bdf8;
    border-bottom: 2px solid #38bdf8;
}

QScrollBar:vertical {
    background: #10131b;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #2f374b;
    border-radius: 5px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #404b66;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #10131b;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #2f374b;
    border-radius: 5px;
    min-width: 24px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QStatusBar {
    background-color: #141720;
    border-top: 1px solid #242938;
    color: #8b95ab;
    font-size: 12px;
}

QSplitter::handle {
    background-color: #252b3b;
}

QMenu {
    background-color: #1a1f2c;
    border: 1px solid #2e364a;
    color: #e6e9f0;
    padding: 4px;
}

QMenu::item {
    padding: 6px 20px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: #0284c7;
    color: #ffffff;
}
"""
