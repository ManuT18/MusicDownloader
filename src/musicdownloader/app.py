"""Application entry point for the MusicDownloader desktop GUI."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from musicdownloader.ui.main_window import MainWindow
from musicdownloader.ui.theme import DARK_STYLESHEET


def main() -> int:
    """Create the Qt application, apply the dark theme, and launch MainWindow."""
    app = QApplication(sys.argv)
    app.setApplicationName("MusicDownloader")
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow()
    window.show()
    return app.exec()
