"""Compact stat card widget."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout


class StatCard(QFrame):
    """Displays a metric value and label inside a dark elevated card."""

    def __init__(self, title: str, value: str = "0", accent: str = "#38bdf8", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("StatTitle")

        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.set_accent(accent)

        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)

    def set_accent(self, accent: str) -> None:
        self.value_label.setStyleSheet(f"color: {accent}; font-size: 21px; font-weight: 700;")

    def set_value(self, value: str | int) -> None:
        self.value_label.setText(str(value))
