"""Main application window with sidebar navigation and cross-view signal wiring."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from musicdownloader.core.config import AppConfig
from musicdownloader.core.models import DependencyStatus
from musicdownloader.ui.theme import get_stylesheet
from musicdownloader.ui.views.downloads_view import DownloadsView
from musicdownloader.ui.views.library_view import LibraryView
from musicdownloader.ui.views.rekordbox_view import RekordboxView
from musicdownloader.ui.views.settings_view import SettingsView


class MainWindow(QMainWindow):
    """Top-level DJ Studio window hosting all application views."""

    PAGE_DOWNLOADS = 0
    PAGE_LIBRARY = 1
    PAGE_REKORDBOX = 2
    PAGE_SETTINGS = 3

    def __init__(self, config: AppConfig | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config: AppConfig = config if config is not None else AppConfig.load()
        self._prev_output_dir: str = self.config.output_dir

        self.setWindowTitle("MusicDownloader — DJ Studio")
        self.resize(1220, 780)
        self.setMinimumSize(960, 620)

        self._build_ui()
        self._wire_signals()
        self.apply_theme(self.config.theme, persist=False)

        self.statusBar().showMessage("Listo", 4000)
        QTimer.singleShot(0, self.settings_view.check_dependencies_async)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left sidebar
        sidebar = QFrame(central)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 20, 14, 16)
        sb_layout.setSpacing(6)

        app_title = QLabel("MusicDownloader", sidebar)
        app_title.setObjectName("AppTitle")
        app_subtitle = QLabel("DJ Studio · rekordbox", sidebar)
        app_subtitle.setObjectName("AppSubtitle")
        sb_layout.addWidget(app_title)
        sb_layout.addWidget(app_subtitle)
        sb_layout.addSpacing(18)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []

        nav_labels = (
            (self.PAGE_DOWNLOADS, "Descargas"),
            (self.PAGE_LIBRARY, "Biblioteca & Tags"),
            (self.PAGE_REKORDBOX, "Exportar rekordbox"),
            (self.PAGE_SETTINGS, "Configuración"),
        )
        for page_id, label in nav_labels:
            btn = QPushButton(label, sidebar)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(btn, page_id)
            sb_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_layout.addStretch(1)

        self.btn_theme_toggle = QPushButton(sidebar)
        self.btn_theme_toggle.setObjectName("ThemeToggleButton")
        self.btn_theme_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_toggle.clicked.connect(self.toggle_theme)
        sb_layout.addWidget(self.btn_theme_toggle)

        root.addWidget(sidebar)

        # Right content area
        content = QWidget(central)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        # Subtle dependency warning banner
        self.warning_container = QWidget(content)
        wc_layout = QVBoxLayout(self.warning_container)
        wc_layout.setContentsMargins(20, 12, 20, 0)
        wc_layout.setSpacing(0)

        self.warning_banner = QFrame(self.warning_container)
        self.warning_banner.setObjectName("WarningBanner")
        wb_layout = QHBoxLayout(self.warning_banner)
        wb_layout.setContentsMargins(14, 10, 14, 10)
        wb_layout.setSpacing(12)

        self.warning_label = QLabel("", self.warning_banner)
        self.warning_label.setWordWrap(True)
        wb_layout.addWidget(self.warning_label, 1)

        self.btn_fix_deps = QPushButton("Ir a Configuración", self.warning_banner)
        self.btn_fix_deps.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix_deps.clicked.connect(lambda: self._navigate(self.PAGE_SETTINGS))
        wb_layout.addWidget(self.btn_fix_deps)

        wc_layout.addWidget(self.warning_banner)
        self.warning_container.setVisible(False)
        content_layout.addWidget(self.warning_container)

        # Stacked views
        self.stack = QStackedWidget(content)
        self.downloads_view = DownloadsView(self.config, self.stack)
        self.library_view = LibraryView(self.config, self.stack)
        self.rekordbox_view = RekordboxView(self.config, self.stack)
        self.settings_view = SettingsView(self.config, self.stack)

        self.stack.addWidget(self.downloads_view)
        self.stack.addWidget(self.library_view)
        self.stack.addWidget(self.rekordbox_view)
        self.stack.addWidget(self.settings_view)
        content_layout.addWidget(self.stack, 1)

        root.addWidget(content, 1)

        self._navigate(self.PAGE_DOWNLOADS)

    def _wire_signals(self) -> None:
        self.nav_group.idClicked.connect(self._navigate)

        self.downloads_view.status_message.connect(self._show_status)
        self.library_view.status_message.connect(self._show_status)
        self.rekordbox_view.status_message.connect(self._show_status)
        self.settings_view.status_message.connect(self._show_status)

        self.library_view.library_changed.connect(self.rekordbox_view.set_tracks)
        self.downloads_view.downloads_completed.connect(self._on_downloads_completed)
        self.settings_view.config_saved.connect(self._on_config_saved)
        self.settings_view.dependencies_checked.connect(self._on_dependencies_checked)

    def apply_theme(self, theme: str, *, persist: bool = True) -> None:
        """Apply dark or light theme across the entire application."""
        normalized = "light" if theme == "light" else "dark"
        self.config.theme = normalized
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(get_stylesheet(normalized))
        if normalized == "light":
            self.btn_theme_toggle.setText("🌙  Tema oscuro")
        else:
            self.btn_theme_toggle.setText("☀️  Tema claro")

        self.downloads_view.apply_theme(normalized)
        self.library_view.apply_theme(normalized)
        self.settings_view.apply_theme(normalized)
        self.settings_view.sync_theme_selector(normalized)

        if persist:
            self.config.save()

    def toggle_theme(self) -> None:
        """Switch between dark and light themes and persist preference."""
        next_theme = "light" if self.config.theme != "light" else "dark"
        self.apply_theme(next_theme, persist=True)
        label = "claro" if next_theme == "light" else "oscuro"
        self.statusBar().showMessage(f"Tema {label} activado.", 4000)

    def _navigate(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            btn = self.nav_group.button(index)
            if btn is not None and not btn.isChecked():
                btn.setChecked(True)

    def _show_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 6000)

    def _on_downloads_completed(self) -> None:
        self.statusBar().showMessage(
            "Lote de descargas finalizado. Podés revisar tags en Biblioteca o exportar a rekordbox.",
            6000,
        )

    def _on_config_saved(self) -> None:
        self.apply_theme(self.config.theme, persist=False)
        self.downloads_view.refresh_format_badge()
        if (
            self.library_view.current_dir == self._prev_output_dir
            and self.config.output_dir != self._prev_output_dir
        ):
            self.library_view.current_dir = self.config.output_dir
            self.library_view.dir_input.setText(self.config.output_dir)
        self._prev_output_dir = self.config.output_dir

    def _on_dependencies_checked(self, deps: list[DependencyStatus]) -> None:
        missing = [d.name for d in deps if d.required and not d.installed]
        if missing:
            joined = ", ".join(missing)
            self.warning_label.setText(
                f"Falta(n) dependencia(s) requerida(s): {joined}. "
                "Algunas descargas o conversiones pueden fallar hasta instalarlas."
            )
            self.warning_container.setVisible(True)
        else:
            self.warning_container.setVisible(False)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.downloads_view.is_downloading():
            reply = QMessageBox.question(
                self,
                "Descargas en curso",
                "Hay descargas activas en este momento.\n¿Querés cancelarlas y cerrar la aplicación?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.downloads_view.shutdown()
        super().closeEvent(event)
