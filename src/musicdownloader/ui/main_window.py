# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Main application window with clean 3-view navigation and seamless auto-updater."""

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

from musicdownloader import __version__
from musicdownloader.core.config import AppConfig
from musicdownloader.core.models import DependencyStatus
from musicdownloader.core.updater import UpdateInfo, relaunch_current_process
from musicdownloader.ui.theme import get_stylesheet
from musicdownloader.ui.views.downloads_view import DownloadsView
from musicdownloader.ui.views.library_view import LibraryView
from musicdownloader.ui.views.settings_view import SettingsView
from musicdownloader.ui.workers import ApplyUpdateWorker, UpdateCheckWorker, start_worker


class MainWindow(QMainWindow):
    """Top-level DJ Studio window hosting Descargar, Mi Música, and Ajustes."""

    PAGE_DOWNLOADS = 0
    PAGE_LIBRARY = 1
    PAGE_SETTINGS = 2

    def __init__(self, config: AppConfig | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config: AppConfig = config if config is not None else AppConfig.load()
        self._prev_output_dir: str = self.config.output_dir
        self._pending_update: UpdateInfo | None = None
        self._manual_update_check: bool = False
        self._upd_check_thread = None
        self._upd_check_worker: UpdateCheckWorker | None = None
        self._upd_apply_thread = None
        self._upd_apply_worker: ApplyUpdateWorker | None = None
        self._restarting_for_update: bool = False

        self.setWindowTitle(f"MusicDownloader — DJ Studio (v{__version__})")
        self.resize(1100, 720)
        self.setMinimumSize(880, 560)

        self._build_ui()
        self._wire_signals()
        self.apply_theme(self.config.theme, persist=False)

        self.statusBar().showMessage("Listo", 4000)
        QTimer.singleShot(0, self.settings_view.check_dependencies_async)
        if self.config.auto_check_updates:
            QTimer.singleShot(800, lambda: self.check_updates_async(manual=False))

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left sidebar
        sidebar = QFrame(central)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(205)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 22, 14, 16)
        sb_layout.setSpacing(6)

        app_title = QLabel("MusicDownloader", sidebar)
        app_title.setObjectName("AppTitle")
        app_subtitle = QLabel("DJ Studio · rekordbox", sidebar)
        app_subtitle.setObjectName("AppSubtitle")
        sb_layout.addWidget(app_title)
        sb_layout.addWidget(app_subtitle)
        sb_layout.addSpacing(20)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []

        nav_labels = (
            (self.PAGE_DOWNLOADS, "Descargar"),
            (self.PAGE_LIBRARY, "Mi Música"),
            (self.PAGE_SETTINGS, "Ajustes"),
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

        # Update notification banner (hidden until update is available)
        self.update_container = QWidget(content)
        uc_layout = QVBoxLayout(self.update_container)
        uc_layout.setContentsMargins(24, 12, 24, 0)
        uc_layout.setSpacing(0)

        self.update_banner = QFrame(self.update_container)
        self.update_banner.setObjectName("InfoBanner")
        ub_layout = QHBoxLayout(self.update_banner)
        ub_layout.setContentsMargins(14, 9, 14, 9)
        ub_layout.setSpacing(10)

        self.update_label = QLabel("", self.update_banner)
        self.update_label.setWordWrap(True)
        ub_layout.addWidget(self.update_label, 1)

        self.btn_apply_update = QPushButton("Actualizar ahora", self.update_banner)
        self.btn_apply_update.setObjectName("PrimaryButton")
        self.btn_apply_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_update.clicked.connect(self.apply_pending_update)
        ub_layout.addWidget(self.btn_apply_update)

        self.btn_dismiss_update = QPushButton("×", self.update_banner)
        self.btn_dismiss_update.setObjectName("SubtleButton")
        self.btn_dismiss_update.setFixedWidth(28)
        self.btn_dismiss_update.clicked.connect(lambda: self.update_container.setVisible(False))
        ub_layout.addWidget(self.btn_dismiss_update)

        uc_layout.addWidget(self.update_banner)
        self.update_container.setVisible(False)
        content_layout.addWidget(self.update_container)

        # Dependency warning banner
        self.warning_container = QWidget(content)
        wc_layout = QVBoxLayout(self.warning_container)
        wc_layout.setContentsMargins(24, 12, 24, 0)
        wc_layout.setSpacing(0)

        self.warning_banner = QFrame(self.warning_container)
        self.warning_banner.setObjectName("WarningBanner")
        wb_layout = QHBoxLayout(self.warning_banner)
        wb_layout.setContentsMargins(14, 9, 14, 9)
        wb_layout.setSpacing(12)

        self.warning_label = QLabel("", self.warning_banner)
        self.warning_label.setWordWrap(True)
        wb_layout.addWidget(self.warning_label, 1)

        self.btn_fix_deps = QPushButton("Ver en Ajustes", self.warning_banner)
        self.btn_fix_deps.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix_deps.clicked.connect(self._open_advanced_settings)
        wb_layout.addWidget(self.btn_fix_deps)

        wc_layout.addWidget(self.warning_banner)
        self.warning_container.setVisible(False)
        content_layout.addWidget(self.warning_container)

        # Stacked views (3 clean pages)
        self.stack = QStackedWidget(content)
        self.downloads_view = DownloadsView(self.config, self.stack)
        self.library_view = LibraryView(self.config, self.stack)
        self.settings_view = SettingsView(self.config, self.stack)

        self.stack.addWidget(self.downloads_view)
        self.stack.addWidget(self.library_view)
        self.stack.addWidget(self.settings_view)
        content_layout.addWidget(self.stack, 1)

        root.addWidget(content, 1)

        self._navigate(self.PAGE_DOWNLOADS)

    def _wire_signals(self) -> None:
        self.nav_group.idClicked.connect(self._navigate)

        self.downloads_view.status_message.connect(self._show_status)
        self.library_view.status_message.connect(self._show_status)
        self.settings_view.status_message.connect(self._show_status)

        self.downloads_view.downloads_completed.connect(self._on_downloads_completed)
        self.downloads_view.go_to_library.connect(self._open_library_and_scan)
        self.settings_view.config_saved.connect(self._on_config_saved)
        self.settings_view.dependencies_checked.connect(self._on_dependencies_checked)
        self.settings_view.check_updates_requested.connect(lambda: self.check_updates_async(manual=True))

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

    def _open_library_and_scan(self) -> None:
        self._navigate(self.PAGE_LIBRARY)
        self.library_view.scan_now()

    def _open_advanced_settings(self) -> None:
        self._navigate(self.PAGE_SETTINGS)
        if not self.settings_view.btn_toggle_adv.isChecked():
            self.settings_view.btn_toggle_adv.setChecked(True)

    def _show_status(self, message: str) -> None:
        self.statusBar().showMessage(message, 6000)

    def _on_downloads_completed(self) -> None:
        self.statusBar().showMessage("Descargas finalizadas.", 6000)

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
                f"Falta(n) dependencia(s) requerida(s): {joined}."
            )
            self.warning_container.setVisible(True)
        else:
            self.warning_container.setVisible(False)

    # --- Seamless auto-update ---
    def check_updates_async(self, *, manual: bool = False) -> None:
        if self._upd_check_thread is not None:
            return
        self._manual_update_check = manual
        if manual:
            self.settings_view.btn_check_app_update.setEnabled(False)
            self.settings_view.btn_check_app_update.setText("Buscando...")
            self.statusBar().showMessage("Buscando actualizaciones en GitHub...", 4000)
        worker = UpdateCheckWorker()
        worker.finished.connect(self._on_update_checked)
        self._upd_check_thread, self._upd_check_worker = start_worker(worker, self)

    def _on_update_checked(self, info: UpdateInfo) -> None:
        self._upd_check_thread = None
        self._upd_check_worker = None
        self.settings_view.btn_check_app_update.setEnabled(True)
        self.settings_view.btn_check_app_update.setText("Buscar actualización ahora")

        if info.available:
            self._pending_update = info
            self.update_label.setText(f"{info.summary} Se va a aplicar y reiniciar automáticamente.")
            self.update_container.setVisible(True)
            self.statusBar().showMessage(info.summary, 6000)
        elif self._manual_update_check:
            msg = info.error or info.summary or "Ya tenés la última versión."
            if info.error:
                QMessageBox.warning(self, "Error al buscar actualizaciones", msg)
            else:
                QMessageBox.information(self, "Todo actualizado", msg)

    def apply_pending_update(self) -> None:
        if not self._pending_update or self._upd_apply_thread is not None:
            return
        if self.downloads_view.is_downloading():
            QMessageBox.information(
                self,
                "Descargas activas",
                "Esperá o cancelá las descargas antes de actualizar.",
            )
            return
        self.btn_apply_update.setEnabled(False)
        self.btn_apply_update.setText("Actualizando...")
        self.update_label.setText("Descargando actualización, se reiniciará sola en un momento...")
        worker = ApplyUpdateWorker(self._pending_update)
        worker.finished.connect(self._on_update_applied)
        self._upd_apply_thread, self._upd_apply_worker = start_worker(worker, self)

    def _on_update_applied(self, ok: bool, needs_restart: bool, msg: str) -> None:
        self._upd_apply_thread = None
        self._upd_apply_worker = None
        self.btn_apply_update.setEnabled(True)
        self.btn_apply_update.setText("Actualizar ahora")

        if not ok:
            self.update_label.setText(msg)
            QMessageBox.warning(self, "No se pudo actualizar", msg)
            return

        if needs_restart:
            self._restarting_for_update = True
            self.statusBar().showMessage(msg, 4000)
            relaunch_current_process()
            app = QApplication.instance()
            if app is not None:
                QTimer.singleShot(250, app.quit)
            else:
                self.close()
        else:
            self.update_container.setVisible(False)
            QMessageBox.information(self, "Actualización lista", msg)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._restarting_for_update and self.downloads_view.is_downloading():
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
