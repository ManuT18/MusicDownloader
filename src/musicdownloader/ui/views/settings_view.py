# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Simplified Ajustes view with essential options visible and advanced controls folded."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from musicdownloader import __version__
from musicdownloader.core.config import AppConfig, DEFAULT_SUBGENRES, SUPPORTED_FORMATS
from musicdownloader.core.models import DependencyStatus
from musicdownloader.ui.theme import get_theme_colors
from musicdownloader.ui.workers import DependencyCheckWorker, UpdateYtDlpWorker, start_worker


class SettingsView(QWidget):
    """Clean settings page with collapsible advanced options and update controls."""

    config_saved = Signal()
    dependencies_checked = Signal(list)
    check_updates_requested = Signal()
    status_message = Signal(str)

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._last_deps: list[DependencyStatus] = []
        self._dep_thread = None
        self._dep_worker: DependencyCheckWorker | None = None
        self._upd_thread = None
        self._upd_worker: UpdateYtDlpWorker | None = None

        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(14)

        title = QLabel("Ajustes")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("Configurá lo básico. Las opciones técnicas quedan guardadas en 'Opciones avanzadas'.")
        subtitle.setObjectName("SectionSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Essential settings
        basic_box = QGroupBox("Esenciales")
        basic_form = QFormLayout(basic_box)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Oscuro (DJ Studio)", "dark")
        self.theme_combo.addItem("Claro (Daylight)", "light")
        basic_form.addRow("Tema visual:", self.theme_combo)

        out_row = QHBoxLayout()
        self.output_dir_input = QLineEdit()
        btn_out = QPushButton("Elegir...")
        btn_out.clicked.connect(self._browse_output)
        out_row.addWidget(self.output_dir_input, 1)
        out_row.addWidget(btn_out)
        basic_form.addRow("Carpeta de descargas:", out_row)

        self.format_combo = QComboBox()
        self.format_combo.addItems(list(SUPPORTED_FORMATS))
        basic_form.addRow("Formato:", self.format_combo)

        self.quality_combo = QComboBox()
        self.quality_combo.addItem("320 kbps (CBR)", "320")
        self.quality_combo.addItem("256 kbps (CBR)", "256")
        self.quality_combo.addItem("192 kbps (CBR)", "192")
        self.quality_combo.addItem("VBR 0 (variable)", "0")
        basic_form.addRow("Calidad:", self.quality_combo)

        self.dl_workers_spin = QSpinBox()
        self.dl_workers_spin.setRange(1, 16)
        basic_form.addRow("Descargas simultáneas:", self.dl_workers_spin)
        root.addWidget(basic_box)

        # Updates
        upd_box = QGroupBox(f"Actualizaciones (v{__version__})")
        upd_layout = QVBoxLayout(upd_box)
        self.cb_auto_update = QCheckBox("Buscar actualizaciones automáticamente al abrir la app")
        upd_btn_row = QHBoxLayout()
        self.btn_check_app_update = QPushButton("Buscar actualización ahora")
        self.btn_check_app_update.clicked.connect(self.check_updates_requested.emit)
        upd_hint = QLabel("Se actualiza desde GitHub Releases (.exe) o con git pull (código) y reinicia sola.")
        upd_hint.setObjectName("MutedLabel")
        upd_hint.setWordWrap(True)
        upd_btn_row.addWidget(self.btn_check_app_update)
        upd_btn_row.addWidget(upd_hint, 1)
        upd_layout.addWidget(self.cb_auto_update)
        upd_layout.addLayout(upd_btn_row)
        root.addWidget(upd_box)

        # Save + Advanced toggle row
        top_btns = QHBoxLayout()
        self.btn_save = QPushButton("Guardar ajustes")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_save.setMinimumHeight(38)
        self.btn_save.clicked.connect(self._save_settings)

        self.btn_toggle_adv = QPushButton("Opciones avanzadas ▸")
        self.btn_toggle_adv.setObjectName("SubtleButton")
        self.btn_toggle_adv.setCheckable(True)
        self.btn_toggle_adv.setMinimumHeight(38)
        self.btn_toggle_adv.toggled.connect(self._toggle_advanced)

        top_btns.addWidget(self.btn_save)
        top_btns.addWidget(self.btn_toggle_adv)
        top_btns.addStretch(1)
        root.addLayout(top_btns)

        # Collapsible advanced panel
        self.advanced_widget = QWidget()
        adv_layout = QVBoxLayout(self.advanced_widget)
        adv_layout.setContentsMargins(0, 4, 0, 0)
        adv_layout.setSpacing(12)

        adv_box = QGroupBox("Rutas y motor de descarga")
        adv_form = QFormLayout(adv_box)

        arch_row = QHBoxLayout()
        self.archive_input = QLineEdit()
        self.archive_input.setPlaceholderText("(por defecto: <carpeta_descargas>/descargados.txt)")
        btn_arch = QPushButton("Elegir...")
        btn_arch.clicked.connect(self._browse_archive)
        arch_row.addWidget(self.archive_input, 1)
        arch_row.addWidget(btn_arch)
        adv_form.addRow("Historial (descargados.txt):", arch_row)

        ff_row = QHBoxLayout()
        self.ffmpeg_input = QLineEdit()
        self.ffmpeg_input.setPlaceholderText("Detección automática en PATH")
        btn_ff = QPushButton("Elegir...")
        btn_ff.clicked.connect(self._browse_ffmpeg)
        ff_row.addWidget(self.ffmpeg_input, 1)
        ff_row.addWidget(btn_ff)
        adv_form.addRow("Ruta de FFmpeg:", ff_row)

        self.js_combo = QComboBox()
        self.js_combo.addItems(["Automático (deno/node)", "deno", "node"])
        adv_form.addRow("Runtime JS:", self.js_combo)

        self.ff_workers_spin = QSpinBox()
        self.ff_workers_spin.setRange(1, 16)
        adv_form.addRow("Semáforo FFmpeg (CPU):", self.ff_workers_spin)

        self.max_dur_spin = QSpinBox()
        self.max_dur_spin.setRange(1, 120)
        self.max_dur_spin.setSuffix(" min")
        adv_form.addRow("Duración máx. por tema:", self.max_dur_spin)

        self.candidates_spin = QSpinBox()
        self.candidates_spin.setRange(1, 10)
        adv_form.addRow("Candidatos a evaluar:", self.candidates_spin)

        self.min_size_spin = QSpinBox()
        self.min_size_spin.setRange(10, 5000)
        self.min_size_spin.setSuffix(" KB")
        adv_form.addRow("Tamaño mín. válido:", self.min_size_spin)

        self.cb_cover = QCheckBox("Incrustar carátula en cada archivo")
        self.cb_clean = QCheckBox("Limpiar títulos/artistas al guardar tags")
        self.cb_retry = QCheckBox("Reintento automático de errores HTTP 403")
        adv_form.addRow("", self.cb_cover)
        adv_form.addRow("", self.cb_clean)
        adv_form.addRow("", self.cb_retry)
        adv_layout.addWidget(adv_box)

        genres_box = QGroupBox("Subgéneros personalizados (uno por línea)")
        genres_layout = QVBoxLayout(genres_box)
        self.genres_edit = QPlainTextEdit()
        self.genres_edit.setFixedHeight(130)
        btn_reset_genres = QPushButton("Restaurar por defecto")
        btn_reset_genres.clicked.connect(lambda: self.genres_edit.setPlainText("\n".join(DEFAULT_SUBGENRES)))
        g_btns = QHBoxLayout()
        g_btns.addWidget(btn_reset_genres)
        g_btns.addStretch(1)
        genres_layout.addWidget(self.genres_edit)
        genres_layout.addLayout(g_btns)
        adv_layout.addWidget(genres_box)

        dep_box = QGroupBox("Dependencias del sistema")
        dep_layout = QVBoxLayout(dep_box)
        dep_bar = QHBoxLayout()
        self.btn_check_deps = QPushButton("Comprobar ahora")
        self.btn_check_deps.clicked.connect(self.check_dependencies_async)
        self.btn_update_ytdlp = QPushButton("Actualizar yt-dlp")
        self.btn_update_ytdlp.clicked.connect(self._update_ytdlp)
        dep_bar.addWidget(self.btn_check_deps)
        dep_bar.addWidget(self.btn_update_ytdlp)
        dep_bar.addStretch(1)
        dep_layout.addLayout(dep_bar)

        self.dep_table = QTableWidget(0, 4)
        self.dep_table.setAlternatingRowColors(True)
        self.dep_table.setMinimumHeight(195)
        self.dep_table.setHorizontalHeaderLabels(["Componente", "Estado", "Versión / Ruta", "Instalación"])
        dh = self.dep_table.horizontalHeader()
        dh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        dh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.dep_table.verticalHeader().setVisible(False)
        dep_layout.addWidget(self.dep_table)
        adv_layout.addWidget(dep_box)

        self.advanced_widget.setVisible(False)
        root.addWidget(self.advanced_widget)
        root.addStretch(1)

        scroll.setWidget(inner)
        outer.addWidget(scroll)

    def _toggle_advanced(self, checked: bool) -> None:
        self.advanced_widget.setVisible(checked)
        self.btn_toggle_adv.setText("Ocultar avanzadas ▾" if checked else "Opciones avanzadas ▸")

    def _load_values(self) -> None:
        c = self.config
        self.sync_theme_selector(c.theme)
        self.output_dir_input.setText(c.output_dir)
        self.archive_input.setText(c.archive_file)
        self.ffmpeg_input.setText(c.ffmpeg_location)
        self.js_combo.setCurrentText(c.js_runtime if c.js_runtime in ("deno", "node") else "Automático (deno/node)")
        self.format_combo.setCurrentText(c.audio_format)
        idx = self.quality_combo.findData(c.audio_quality)
        if idx >= 0:
            self.quality_combo.setCurrentIndex(idx)
        self.dl_workers_spin.setValue(c.max_download_workers)
        self.ff_workers_spin.setValue(c.max_ffmpeg_workers)
        self.max_dur_spin.setValue(max(1, round(c.max_duration_sec / 60)))
        self.candidates_spin.setValue(c.search_candidates)
        self.min_size_spin.setValue(c.min_valid_size_kb)
        self.cb_cover.setChecked(c.embed_thumbnail)
        self.cb_clean.setChecked(c.clean_tags_on_download)
        self.cb_retry.setChecked(c.auto_retry_failed)
        self.cb_auto_update.setChecked(c.auto_check_updates)
        self.genres_edit.setPlainText("\n".join(c.subgenres))

    def sync_theme_selector(self, theme: str) -> None:
        idx = self.theme_combo.findData("light" if theme == "light" else "dark")
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)

    def apply_theme(self, theme: str) -> None:
        if not self._last_deps:
            return
        colors = get_theme_colors(theme)
        for row, dep in enumerate(self._last_deps):
            st_item = self.dep_table.item(row, 1)
            if st_item is None:
                continue
            if dep.installed:
                st_item.setForeground(QColor(colors["success"]))
            elif dep.required:
                st_item.setForeground(QColor(colors["danger"]))
            else:
                st_item.setForeground(QColor(colors["warning"]))

    def _browse_output(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Elegir carpeta de descargas", self.output_dir_input.text())
        if d:
            self.output_dir_input.setText(d)

    def _browse_archive(self) -> None:
        f, _ = QFileDialog.getSaveFileName(self, "Elegir archivo descargados.txt", self.archive_input.text(), "Texto (*.txt)")
        if f:
            self.archive_input.setText(f)

    def _browse_ffmpeg(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Seleccionar ejecutable ffmpeg", self.ffmpeg_input.text())
        if f:
            self.ffmpeg_input.setText(f)

    def _save_settings(self) -> None:
        self.config.theme = str(self.theme_combo.currentData() or "dark")
        self.config.output_dir = self.output_dir_input.text().strip() or self.config.output_dir
        self.config.archive_file = self.archive_input.text().strip()
        self.config.ffmpeg_location = self.ffmpeg_input.text().strip()
        js_text = self.js_combo.currentText()
        self.config.js_runtime = js_text if js_text in ("deno", "node") else ""
        self.config.audio_format = self.format_combo.currentText()
        self.config.audio_quality = str(self.quality_combo.currentData())
        self.config.max_download_workers = self.dl_workers_spin.value()
        self.config.max_ffmpeg_workers = self.ff_workers_spin.value()
        self.config.max_duration_sec = self.max_dur_spin.value() * 60
        self.config.search_candidates = self.candidates_spin.value()
        self.config.min_valid_size_kb = self.min_size_spin.value()
        self.config.embed_thumbnail = self.cb_cover.isChecked()
        self.config.clean_tags_on_download = self.cb_clean.isChecked()
        self.config.auto_retry_failed = self.cb_retry.isChecked()
        self.config.auto_check_updates = self.cb_auto_update.isChecked()
        subgenres = [line.strip() for line in self.genres_edit.toPlainText().splitlines() if line.strip()]
        if subgenres:
            self.config.subgenres = subgenres
        path = self.config.save()
        self.config_saved.emit()
        self.status_message.emit(f"Ajustes guardados en {path}")

    def check_dependencies_async(self) -> None:
        if self._dep_thread is not None:
            return
        self.btn_check_deps.setEnabled(False)
        self.btn_check_deps.setText("Comprobando...")
        worker = DependencyCheckWorker(self.config.ffmpeg_location, self.config.js_runtime)
        worker.finished.connect(self._on_deps_checked)
        self._dep_thread, self._dep_worker = start_worker(worker, self)

    def _on_deps_checked(self, deps: list[DependencyStatus]) -> None:
        self._dep_thread = None
        self._dep_worker = None
        self._last_deps = list(deps)
        self.btn_check_deps.setEnabled(True)
        self.btn_check_deps.setText("Comprobar ahora")

        colors = get_theme_colors(self.config.theme)
        self.dep_table.setRowCount(len(deps))
        for row, dep in enumerate(deps):
            name_item = QTableWidgetItem(dep.name + (" *" if dep.required else ""))
            name_item.setToolTip(dep.purpose)
            name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

            status_text = "Instalado" if dep.installed else ("Falta (Requerido)" if dep.required else "Opcional")
            st_item = QTableWidgetItem(status_text)
            st_item.setFlags(st_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if dep.installed:
                st_item.setForeground(QColor(colors["success"]))
            elif dep.required:
                st_item.setForeground(QColor(colors["danger"]))
            else:
                st_item.setForeground(QColor(colors["warning"]))

            ver_text = dep.version or dep.path or "-"
            ver_item = QTableWidgetItem(ver_text)
            ver_item.setFlags(ver_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

            hint_item = QTableWidgetItem("" if dep.installed else dep.install_hint)
            hint_item.setFlags(hint_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

            self.dep_table.setItem(row, 0, name_item)
            self.dep_table.setItem(row, 1, st_item)
            self.dep_table.setItem(row, 2, ver_item)
            self.dep_table.setItem(row, 3, hint_item)

        self.dependencies_checked.emit(deps)

    def _update_ytdlp(self) -> None:
        if self._upd_thread is not None:
            return
        self.btn_update_ytdlp.setEnabled(False)
        self.btn_update_ytdlp.setText("Actualizando...")
        self.status_message.emit("Actualizando yt-dlp...")
        worker = UpdateYtDlpWorker()
        worker.finished.connect(self._on_ytdlp_updated)
        self._upd_thread, self._upd_worker = start_worker(worker, self)

    def _on_ytdlp_updated(self, ok: bool, msg: str) -> None:
        self._upd_thread = None
        self._upd_worker = None
        self.btn_update_ytdlp.setEnabled(True)
        self.btn_update_ytdlp.setText("Actualizar yt-dlp")
        if ok:
            QMessageBox.information(self, "yt-dlp actualizado", msg)
            self.check_dependencies_async()
        else:
            QMessageBox.warning(self, "No se pudo actualizar", msg)
        self.status_message.emit(msg)
