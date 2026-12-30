"""Application entry point for the MusicDownloader desktop GUI."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from musicdownloader.core.config import AppConfig
from musicdownloader.ui.main_window import MainWindow
from musicdownloader.ui.theme import get_stylesheet


def main() -> int:
    """Create the Qt application, apply the configured theme, and launch MainWindow."""
    app = QApplication(sys.argv)
    app.setApplicationName("MusicDownloader")

    config = AppConfig.load()
    app.setStyleSheet(get_stylesheet(config.theme))

    window = MainWindow(config=config)
    window.show()
    return app.exec()
