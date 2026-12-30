"""Cohesive dark and light DJ-studio stylesheets and semantic colors for PySide6."""

from __future__ import annotations

THEME_COLORS: dict[str, dict[str, str]] = {
    "dark": {
        "accent": "#38bdf8",
        "primary": "#0ea5e9",
        "success": "#10b981",
        "warning": "#f59e0b",
        "purple": "#a78bfa",
        "danger": "#f43f5e",
        "muted": "#94a3b8",
        "subtle": "#64748b",
    },
    "light": {
        "accent": "#0284c7",
        "primary": "#0369a1",
        "success": "#059669",
        "warning": "#b45309",
        "purple": "#7c3aed",
        "danger": "#e11d48",
        "muted": "#475569",
        "subtle": "#64748b",
    },
}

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

QPushButton#ThemeToggleButton {
    background-color: #1b202d;
    border: 1px solid #2b3347;
    border-radius: 8px;
    padding: 8px 12px;
    color: #cbd5e1;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}

QPushButton#ThemeToggleButton:hover {
    background-color: #252c3d;
    border-color: #3b4661;
    color: #f8fafc;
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

QFrame#WarningBanner QLabel {
    color: #fde68a;
    font-weight: 500;
}

QLabel#GuideTitle {
    font-weight: 700;
    color: #38bdf8;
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

QScrollArea {
    background-color: #0f1117;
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

/* Simplified 3-view helpers */
QFrame#InfoBanner {
    background-color: #0c2a3f;
    border: 1px solid #0284c7;
    border-radius: 8px;
}

QFrame#InfoBanner QLabel {
    color: #bae6fd;
    font-weight: 500;
}

QLabel#StepBadge {
    background-color: #0284c7;
    color: #ffffff;
    font-size: 11px;
    font-weight: 700;
    border-radius: 10px;
    padding: 2px 8px;
}

QLabel#StepTitle {
    font-size: 13px;
    font-weight: 700;
    color: #e2e8f0;
}

QLabel#EmptyState {
    color: #64748b;
    font-size: 13px;
    padding: 18px;
}

QPushButton#SubtleButton {
    background-color: transparent;
    border: 1px solid #2b3347;
    color: #9aa5bc;
    font-weight: 600;
    font-size: 12px;
    padding: 5px 10px;
}

QPushButton#SubtleButton:hover {
    background-color: #1c212e;
    color: #e6e9f0;
}
"""

LIGHT_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #f4f6fa;
    color: #0f172a;
    font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #0f172a;
}

/* Sidebar */
#Sidebar {
    background-color: #ffffff;
    border-right: 1px solid #e2e8f0;
}

#AppTitle {
    color: #0f172a;
    font-size: 17px;
    font-weight: 700;
    letter-spacing: 0.2px;
}

#AppSubtitle {
    color: #64748b;
    font-size: 11px;
}

QPushButton#NavButton {
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 10px 14px;
    text-align: left;
    color: #475569;
    font-weight: 600;
    font-size: 13px;
}

QPushButton#NavButton:hover {
    background-color: #f1f5f9;
    color: #0f172a;
}

QPushButton#NavButton:checked {
    background-color: #e0f2fe;
    color: #0284c7;
    border-left: 3px solid #0284c7;
}

QPushButton#ThemeToggleButton {
    background-color: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 8px 12px;
    color: #334155;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}

QPushButton#ThemeToggleButton:hover {
    background-color: #e2e8f0;
    border-color: #94a3b8;
    color: #0f172a;
}

/* Cards & panels */
QFrame#Card {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
}

QFrame#WarningBanner {
    background-color: #fef3c7;
    border: 1px solid #f59e0b;
    border-radius: 8px;
}

QFrame#WarningBanner QLabel {
    color: #92400e;
    font-weight: 600;
}

QLabel#GuideTitle {
    font-weight: 700;
    color: #0284c7;
}

QLabel#SectionTitle {
    font-size: 20px;
    font-weight: 700;
    color: #0f172a;
}

QLabel#SectionSubtitle {
    font-size: 12px;
    color: #64748b;
}

QLabel#MutedLabel {
    color: #64748b;
    font-size: 12px;
}

QLabel#StatValue {
    font-size: 22px;
    font-weight: 700;
    color: #0f172a;
}

QLabel#StatTitle {
    font-size: 11px;
    font-weight: 600;
    color: #64748b;
    text-transform: uppercase;
}

/* Buttons */
QPushButton {
    background-color: #ffffff;
    color: #1e293b;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #f1f5f9;
    border-color: #94a3b8;
}

QPushButton:pressed {
    background-color: #e2e8f0;
}

QPushButton:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}

QPushButton#PrimaryButton {
    background-color: #0284c7;
    border-color: #0284c7;
    color: #ffffff;
}

QPushButton#PrimaryButton:hover {
    background-color: #0369a1;
    border-color: #0369a1;
}

QPushButton#PrimaryButton:disabled {
    background-color: #bae6fd;
    border-color: #bae6fd;
    color: #f0f9ff;
}

QPushButton#SuccessButton {
    background-color: #059669;
    border-color: #059669;
    color: #ffffff;
}

QPushButton#SuccessButton:hover {
    background-color: #047857;
    border-color: #047857;
}

QPushButton#DangerButton {
    background-color: #e11d48;
    border-color: #e11d48;
    color: #ffffff;
}

QPushButton#DangerButton:hover {
    background-color: #be123c;
    border-color: #be123c;
}

/* Inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 6px 10px;
    color: #0f172a;
    selection-background-color: #0284c7;
    selection-color: #ffffff;
}

QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #0284c7;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    selection-background-color: #e0f2fe;
    selection-color: #0f172a;
    color: #0f172a;
}

/* Tables */
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    gridline-color: #e2e8f0;
    selection-background-color: #bae6fd;
    selection-color: #0f172a;
}

QHeaderView::section {
    background-color: #f1f5f9;
    color: #334155;
    font-weight: 700;
    font-size: 12px;
    padding: 7px 8px;
    border: none;
    border-right: 1px solid #e2e8f0;
    border-bottom: 1px solid #cbd5e1;
}

QTableCornerButton::section {
    background-color: #f1f5f9;
    border: none;
}

/* Progress bars */
QProgressBar {
    background-color: #e2e8f0;
    border: none;
    border-radius: 5px;
    text-align: center;
    color: #0f172a;
    font-size: 11px;
    font-weight: 600;
    min-height: 16px;
}

QProgressBar::chunk {
    background-color: #0284c7;
    border-radius: 5px;
}

/* Checkboxes */
QCheckBox {
    spacing: 8px;
    color: #1e293b;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #94a3b8;
    background-color: #ffffff;
}

QCheckBox::indicator:checked {
    background-color: #0284c7;
    border-color: #0284c7;
}

/* Group box */
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    margin-top: 10px;
    padding: 14px 12px 12px 12px;
    font-weight: 700;
    color: #1e293b;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #0284c7;
}

/* Tabs & scrollbars */
QTabWidget::pane {
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    background-color: #ffffff;
}

QTabBar::tab {
    background-color: #e2e8f0;
    color: #475569;
    padding: 8px 16px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #ffffff;
    color: #0284c7;
    border-bottom: 2px solid #0284c7;
}

QScrollBar:vertical {
    background: #f1f5f9;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #cbd5e1;
    border-radius: 5px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #94a3b8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #f1f5f9;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #cbd5e1;
    border-radius: 5px;
    min-width: 24px;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

QStatusBar {
    background-color: #ffffff;
    border-top: 1px solid #e2e8f0;
    color: #64748b;
    font-size: 12px;
}

QSplitter::handle {
    background-color: #e2e8f0;
}

QScrollArea {
    background-color: #f4f6fa;
}

QMenu {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    color: #0f172a;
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

/* Simplified 3-view helpers */
QFrame#InfoBanner {
    background-color: #e0f2fe;
    border: 1px solid #0284c7;
    border-radius: 8px;
}

QFrame#InfoBanner QLabel {
    color: #075985;
    font-weight: 500;
}

QLabel#StepBadge {
    background-color: #0284c7;
    color: #ffffff;
    font-size: 11px;
    font-weight: 700;
    border-radius: 10px;
    padding: 2px 8px;
}

QLabel#StepTitle {
    font-size: 13px;
    font-weight: 700;
    color: #0f172a;
}

QLabel#EmptyState {
    color: #64748b;
    font-size: 13px;
    padding: 18px;
}

QPushButton#SubtleButton {
    background-color: transparent;
    border: 1px solid #cbd5e1;
    color: #475569;
    font-weight: 600;
    font-size: 12px;
    padding: 5px 10px;
}

QPushButton#SubtleButton:hover {
    background-color: #f1f5f9;
    color: #0f172a;
}
"""


def get_stylesheet(theme: str = "dark") -> str:
    """Return the QSS stylesheet for the requested theme ('dark' or 'light')."""
    return LIGHT_STYLESHEET if theme == "light" else DARK_STYLESHEET


def get_theme_colors(theme: str = "dark") -> dict[str, str]:
    """Return semantic accent/status colors tuned for contrast in the active theme."""
    return THEME_COLORS["light"] if theme == "light" else THEME_COLORS["dark"]
