# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Simplified guided download view: 1. Add tracks -> 2. Download -> 3. Go to rekordbox."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from musicdownloader.core.config import AppConfig
from musicdownloader.core.csv_io import (
    export_tracks_to_csv,
    parse_text_list,
    read_tracks_from_csv,
)
from musicdownloader.core.library import suggest_subgenre
from musicdownloader.core.models import DownloadStatus, TrackItem
from musicdownloader.ui.theme import get_theme_colors
from musicdownloader.ui.workers import DownloadWorker, ExpandUrlWorker, start_worker


def _status_color(status: DownloadStatus, theme: str = "dark") -> QColor:
    c = get_theme_colors(theme)
    mapping = {
        DownloadStatus.PENDING: c["muted"],
        DownloadStatus.SEARCHING: c["accent"],
        DownloadStatus.DOWNLOADING: c["primary"],
        DownloadStatus.CONVERTING: c["warning"],
        DownloadStatus.DONE: c["success"],
        DownloadStatus.SKIPPED: c["purple"],
        DownloadStatus.FAILED: c["danger"],
        DownloadStatus.CANCELLED: c["subtle"],
    }
    return QColor(mapping.get(status, c["muted"]))


class PasteListDialog(QDialog):
    """Dialog for pasting a plain list of songs or URLs."""

    def __init__(self, subgenres: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pegar lista de canciones o URLs")
        self.resize(520, 360)

        layout = QVBoxLayout(self)
        hint = QLabel(
            "Pegá una canción o link por línea:\n"
            "• Artista - Canción\n"
            "• Artista - Canción | Subgénero\n"
            "• https://www.youtube.com/watch?v=..."
        )
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        genre_row = QHBoxLayout()
        genre_row.addWidget(QLabel("Género por defecto:"))
        self.genre_combo = QComboBox()
        self.genre_combo.setEditable(True)
        self.genre_combo.addItems(subgenres)
        if "Sin Clasificar" in subgenres:
            self.genre_combo.setCurrentText("Sin Clasificar")
        genre_row.addWidget(self.genre_combo, 1)
        layout.addLayout(genre_row)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText(
            "Soda Stereo - De Música Ligera | Rock Nacional\n"
            "FISHER - Losing It | Tech House\n"
            "Callejero Fino - Tu Turrito | RKT y Turreo"
        )
        layout.addWidget(self.text_edit, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Agregar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_tracks(self) -> list[TrackItem]:
        genre = self.genre_combo.currentText().strip() or "Sin Clasificar"
        return parse_text_list(self.text_edit.toPlainText(), genre)


class DownloadsView(QWidget):
    """Clean, step-guided queue and downloader view."""

    status_message = Signal(str)
    downloads_completed = Signal()
    go_to_library = Signal()

    COL_ARTIST = 0
    COL_TITLE = 1
    COL_GENRE = 2
    COL_STATUS = 3
    COL_PROGRESS = 4

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.tracks: list[TrackItem] = []
        self._row_by_id: dict[str, int] = {}
        self._updating_table = False
        self._dl_thread = None
        self._dl_worker: DownloadWorker | None = None
        self._url_thread = None
        self._url_worker: ExpandUrlWorker | None = None

        self.setAcceptDrops(True)
        self._build_ui()
        self._refresh_summary()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        hdr_text = QVBoxLayout()
        hdr_text.setSpacing(2)
        title = QLabel("Descargar música")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("Agregá tus temas, descargalos en lote y llevalos listos a rekordbox.")
        subtitle.setObjectName("SectionSubtitle")
        hdr_text.addWidget(title)
        hdr_text.addWidget(subtitle)
        hdr.addLayout(hdr_text, 1)

        self.skip_dups_cb = QCheckBox("Omitir repetidos")
        self.skip_dups_cb.setChecked(True)
        self.skip_dups_cb.setToolTip("Evita volver a bajar canciones que ya existen en tu carpeta o historial.")
        hdr.addWidget(self.skip_dups_cb)
        root.addLayout(hdr)

        # Step 1: Add songs card
        step1 = QFrame()
        step1.setObjectName("Card")
        s1_layout = QVBoxLayout(step1)
        s1_layout.setContentsMargins(16, 12, 16, 12)
        s1_layout.setSpacing(10)

        s1_hdr = QHBoxLayout()
        b1 = QLabel("1")
        b1.setObjectName("StepBadge")
        b1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t1 = QLabel("Agregá canciones (CSV, texto o link de YouTube)")
        t1.setObjectName("StepTitle")
        s1_hdr.addWidget(b1)
        s1_hdr.addWidget(t1)
        s1_hdr.addStretch(1)
        self.btn_import_csv = QPushButton("Importar CSV")
        self.btn_import_csv.clicked.connect(self._import_csvs)
        self.btn_paste = QPushButton("Pegar lista")
        self.btn_paste.clicked.connect(self._paste_list)
        s1_hdr.addWidget(self.btn_import_csv)
        s1_hdr.addWidget(self.btn_paste)
        s1_layout.addLayout(s1_hdr)

        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Pegá una URL de video o playlist de YouTube y apretá Enter...")
        self.url_input.returnPressed.connect(self._add_url)
        self.url_genre_combo = QComboBox()
        self.url_genre_combo.setEditable(True)
        self.url_genre_combo.setMinimumWidth(165)
        self.url_genre_combo.addItems(self.config.subgenres)
        if "Sin Clasificar" in self.config.subgenres:
            self.url_genre_combo.setCurrentText("Sin Clasificar")
        self.btn_add_url = QPushButton("Agregar link")
        self.btn_add_url.clicked.connect(self._add_url)
        url_row.addWidget(self.url_input, 1)
        url_row.addWidget(self.url_genre_combo)
        url_row.addWidget(self.btn_add_url)
        s1_layout.addLayout(url_row)
        root.addWidget(step1)

        # Step 2: Queue header
        s2_hdr = QHBoxLayout()
        b2 = QLabel("2")
        b2.setObjectName("StepBadge")
        b2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t2 = QLabel("Revisá tu cola y descargá")
        t2.setObjectName("StepTitle")
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("MutedLabel")

        self.btn_more = QPushButton("Más ▾")
        self.btn_more.setObjectName("SubtleButton")
        more_menu = QMenu(self)
        more_menu.addAction("Auto-clasificar géneros", self._autoclassify_queue)
        more_menu.addAction("Exportar cola a CSV", self._export_csv)
        more_menu.addSeparator()
        more_menu.addAction("Quitar seleccionadas", self._remove_selected)
        more_menu.addAction("Limpiar completadas", self._clear_finished)
        self.btn_more.setMenu(more_menu)

        s2_hdr.addWidget(b2)
        s2_hdr.addWidget(t2)
        s2_hdr.addSpacing(8)
        s2_hdr.addWidget(self.summary_label)
        s2_hdr.addStretch(1)
        s2_hdr.addWidget(self.btn_more)
        root.addLayout(s2_hdr)

        # Empty state + Queue table
        self.empty_label = QLabel(
            "Todavía no hay canciones en la cola.\n"
            "Arrastrá un archivo .csv acá, pegá una lista o agregá un link de YouTube arriba."
        )
        self.empty_label.setObjectName("EmptyState")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_label)

        self.table = QTableWidget(0, 5)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setHorizontalHeaderLabels([
            "Artista",
            "Canción",
            "Subgénero",
            "Estado",
            "Progreso",
        ])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(self.COL_ARTIST, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_TITLE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_GENRE, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_PROGRESS, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(self.COL_ARTIST, 190)
        self.table.setColumnWidth(self.COL_GENRE, 185)
        self.table.setColumnWidth(self.COL_PROGRESS, 150)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._on_item_edited)
        self.table.setVisible(False)
        root.addWidget(self.table, 1)

        # Action bar (primary CTA + optional pause/cancel/retry)
        ctrl_bar = QHBoxLayout()
        ctrl_bar.setSpacing(10)

        self.btn_start = QPushButton("Iniciar descargas")
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.setMinimumHeight(40)
        self.btn_start.clicked.connect(self._start_downloads)

        self.btn_pause = QPushButton("Pausar")
        self.btn_pause.setMinimumHeight(40)
        self.btn_pause.setVisible(False)
        self.btn_pause.clicked.connect(self._toggle_pause)

        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setObjectName("DangerButton")
        self.btn_cancel.setMinimumHeight(40)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._cancel_downloads)

        self.btn_retry = QPushButton("Reintentar errores")
        self.btn_retry.setMinimumHeight(40)
        self.btn_retry.setVisible(False)
        self.btn_retry.clicked.connect(self._retry_failed)

        self.format_badge = QLabel()
        self.format_badge.setObjectName("MutedLabel")
        self.refresh_format_badge()

        self.btn_toggle_log = QPushButton("Ver registro ▸")
        self.btn_toggle_log.setObjectName("SubtleButton")
        self.btn_toggle_log.setCheckable(True)
        self.btn_toggle_log.toggled.connect(self._toggle_log)

        ctrl_bar.addWidget(self.btn_start)
        ctrl_bar.addWidget(self.btn_pause)
        ctrl_bar.addWidget(self.btn_cancel)
        ctrl_bar.addWidget(self.btn_retry)
        ctrl_bar.addStretch(1)
        ctrl_bar.addWidget(self.format_badge)
        ctrl_bar.addWidget(self.btn_toggle_log)
        root.addLayout(ctrl_bar)

        # Collapsible technical log (hidden by default)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1000)
        self.log_view.setFixedHeight(130)
        self.log_view.setStyleSheet('font-family: "Consolas", "Cascadia Mono", monospace; font-size: 12px;')
        self.log_view.setVisible(False)
        root.addWidget(self.log_view)

        # Step 3: Next-step bar (shown after downloads finish)
        self.done_bar = QFrame()
        self.done_bar.setObjectName("Card")
        db_layout = QHBoxLayout(self.done_bar)
        db_layout.setContentsMargins(14, 10, 14, 10)
        db_layout.setSpacing(10)
        b3 = QLabel("3")
        b3.setObjectName("StepBadge")
        b3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_label = QLabel("¡Descargas listas! Ahora podés revisar tags o exportar a rekordbox.")
        self.done_label.setObjectName("StepTitle")
        btn_open_dir = QPushButton("Abrir carpeta")
        btn_open_dir.clicked.connect(self._open_output_dir)
        btn_go_lib = QPushButton("Ir a Mi Música →")
        btn_go_lib.setObjectName("SuccessButton")
        btn_go_lib.clicked.connect(self.go_to_library.emit)
        db_layout.addWidget(b3)
        db_layout.addWidget(self.done_label, 1)
        db_layout.addWidget(btn_open_dir)
        db_layout.addWidget(btn_go_lib)
        self.done_bar.setVisible(False)
        root.addWidget(self.done_bar)

    def _toggle_log(self, checked: bool) -> None:
        self.log_view.setVisible(checked)
        self.btn_toggle_log.setText("Ocultar registro ▾" if checked else "Ver registro ▸")

    def _open_output_dir(self) -> None:
        folder = Path(self.config.output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def refresh_format_badge(self) -> None:
        q = "VBR 0" if self.config.audio_quality == "0" else f"{self.config.audio_quality} kbps"
        self.format_badge.setText(f"{self.config.audio_format.upper()} {q} · {self.config.max_download_workers} hilos")
        cur = self.url_genre_combo.currentText()
        self.url_genre_combo.blockSignals(True)
        self.url_genre_combo.clear()
        self.url_genre_combo.addItems(self.config.subgenres)
        if cur:
            self.url_genre_combo.setCurrentText(cur)
        self.url_genre_combo.blockSignals(False)

    # --- Drag & Drop CSV support ---
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(".csv"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        csv_paths = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if u.toLocalFile().lower().endswith(".csv")
        ]
        if csv_paths:
            self._load_csv_files(csv_paths)

    # --- Queue manipulation ---
    def _import_csvs(self) -> None:
        start_dir = self.config.last_csv_dir or str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar archivo(s) CSV",
            start_dir,
            "Archivos CSV (*.csv *.txt);;Todos los archivos (*)",
        )
        if not files:
            return
        self.config.last_csv_dir = str(Path(files[0]).parent)
        self.config.save()
        self._load_csv_files(files)

    def _load_csv_files(self, paths: list[str]) -> None:
        added: list[TrackItem] = []
        for p in paths:
            items = read_tracks_from_csv(p)
            added.extend(items)
            self.append_log(f"CSV cargado: {Path(p).name} ({len(items)} temas)")
        if added:
            self.add_tracks(added)
            self.status_message.emit(f"Se agregaron {len(added)} canciones a la cola.")
        else:
            QMessageBox.information(self, "Sin temas", "No se encontraron canciones válidas en los archivos elegidos.")

    def _paste_list(self) -> None:
        dlg = PasteListDialog(self.config.subgenres, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            items = dlg.get_tracks()
            if items:
                self.add_tracks(items)
                self.append_log(f"Lista pegada: {len(items)} temas agregados.")

    def _add_url(self) -> None:
        url = self.url_input.text().strip()
        if not url:
            return
        if not (url.startswith("http://") or url.startswith("https://")):
            QMessageBox.warning(self, "URL inválida", "Pegá un link que empiece con https:// o http://")
            return
        if self._url_thread is not None:
            self.status_message.emit("Ya se está leyendo un link, esperá un segundo...")
            return

        genre = self.url_genre_combo.currentText().strip() or "Sin Clasificar"
        self.btn_add_url.setEnabled(False)
        self.btn_add_url.setText("Leyendo...")
        self.append_log(f"Analizando URL: {url}")

        worker = ExpandUrlWorker(url, genre, self.config)
        worker.finished.connect(self._on_url_expanded)
        self._url_thread, self._url_worker = start_worker(worker, self)

    def _on_url_expanded(self, tracks: list, error: str) -> None:
        self._url_thread = None
        self._url_worker = None
        self.btn_add_url.setEnabled(True)
        self.btn_add_url.setText("Agregar link")
        if error:
            self.append_log(f"Error al leer URL: {error}")
            QMessageBox.warning(self, "Error leyendo link", error)
            return
        if not tracks:
            self.append_log("No se encontraron videos en ese link.")
            return
        self.url_input.clear()
        self.add_tracks(tracks)
        self.append_log(f"Link agregado: {len(tracks)} tema(s).")

    def add_tracks(self, items: list[TrackItem]) -> None:
        self._updating_table = True
        try:
            for item in items:
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.tracks.append(item)
                self._row_by_id[item.id] = row
                self._populate_row(row, item)
        finally:
            self._updating_table = False
        self._refresh_summary()

    def _populate_row(self, row: int, item: TrackItem) -> None:
        artist_cell = QTableWidgetItem(item.artist)
        artist_cell.setData(Qt.ItemDataRole.UserRole, item.id)
        title_cell = QTableWidgetItem(item.title or item.url)
        genre_cell = QTableWidgetItem(item.genre)

        status_cell = QTableWidgetItem(item.status.value.capitalize())
        status_cell.setFlags(status_cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
        status_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        status_cell.setForeground(_status_color(item.status, self.config.theme))
        if item.message:
            status_cell.setToolTip(item.message)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(round(item.progress)))

        self.table.setItem(row, self.COL_ARTIST, artist_cell)
        self.table.setItem(row, self.COL_TITLE, title_cell)
        self.table.setItem(row, self.COL_GENRE, genre_cell)
        self.table.setItem(row, self.COL_STATUS, status_cell)
        self.table.setCellWidget(row, self.COL_PROGRESS, bar)

    def _update_row(self, item: TrackItem) -> None:
        row = self._row_by_id.get(item.id)
        if row is None or row >= self.table.rowCount():
            return
        self._updating_table = True
        try:
            self.table.item(row, self.COL_ARTIST).setText(item.artist)
            self.table.item(row, self.COL_TITLE).setText(item.title or item.url)
            self.table.item(row, self.COL_GENRE).setText(item.genre)

            status_item = self.table.item(row, self.COL_STATUS)
            label = item.status.value.capitalize()
            if item.status == DownloadStatus.DOWNLOADING and item.eta:
                label = f"Bajando ({item.eta})"
            status_item.setText(label)
            status_item.setForeground(_status_color(item.status, self.config.theme))
            status_item.setToolTip(item.message or "")

            bar = self.table.cellWidget(row, self.COL_PROGRESS)
            if isinstance(bar, QProgressBar):
                bar.setValue(int(round(item.progress)))
        finally:
            self._updating_table = False
        self._refresh_summary()

    def _on_item_edited(self, cell: QTableWidgetItem) -> None:
        if self._updating_table:
            return
        row = cell.row()
        if row < 0 or row >= len(self.tracks):
            return
        track = self.tracks[row]
        if cell.column() == self.COL_ARTIST:
            track.artist = cell.text().strip()
        elif cell.column() == self.COL_TITLE:
            track.title = cell.text().strip()
        elif cell.column() == self.COL_GENRE:
            track.genre = cell.text().strip() or "Sin Clasificar"

    def _autoclassify_queue(self) -> None:
        changed = 0
        self._updating_table = True
        try:
            for row, track in enumerate(self.tracks):
                suggested = suggest_subgenre(track.artist, track.title, fallback="")
                if suggested and suggested != "Sin Clasificar" and suggested != track.genre:
                    track.genre = suggested
                    self.table.item(row, self.COL_GENRE).setText(suggested)
                    changed += 1
        finally:
            self._updating_table = False
        self.append_log(f"Auto-clasificación aplicada: {changed} subgénero(s) actualizados.")
        self.status_message.emit(f"Auto-clasificación: {changed} género(s) actualizados.")

    def _export_csv(self) -> None:
        if not self.tracks:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar cola a CSV",
            str(Path(self.config.output_dir) / "cola_descargas.csv"),
            "CSV (*.csv)",
        )
        if not path:
            return
        export_tracks_to_csv(self.tracks, path)
        self.append_log(f"Cola exportada a: {path}")

    def _remove_selected(self) -> None:
        if self._dl_thread is not None:
            QMessageBox.information(self, "Descarga activa", "Esperá o cancelá antes de quitar filas.")
            return
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.tracks):
                self.tracks.pop(r)
        self._rebuild_table()

    def _clear_finished(self) -> None:
        if self._dl_thread is not None:
            return
        self.tracks = [
            t for t in self.tracks
            if t.status not in (DownloadStatus.DONE, DownloadStatus.SKIPPED, DownloadStatus.CANCELLED)
        ]
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self._updating_table = True
        try:
            self.table.setRowCount(0)
            self._row_by_id.clear()
            for row, item in enumerate(self.tracks):
                self.table.insertRow(row)
                self._row_by_id[item.id] = row
                self._populate_row(row, item)
        finally:
            self._updating_table = False
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        total = len(self.tracks)
        has_items = total > 0
        self.empty_label.setVisible(not has_items)
        self.table.setVisible(has_items)

        done = sum(1 for t in self.tracks if t.status == DownloadStatus.DONE)
        skipped = sum(1 for t in self.tracks if t.status == DownloadStatus.SKIPPED)
        failed = sum(1 for t in self.tracks if t.status == DownloadStatus.FAILED)

        if not has_items:
            self.summary_label.setText("")
        else:
            parts = [f"{total} en cola"]
            if done:
                parts.append(f"{done} listas")
            if skipped:
                parts.append(f"{skipped} repetidas")
            if failed:
                parts.append(f"{failed} errores")
            self.summary_label.setText("·  " + "  ·  ".join(parts))

        if self._dl_thread is None:
            self.btn_retry.setVisible(failed > 0)

    def append_log(self, message: str) -> None:
        self.log_view.appendPlainText(message)

    # --- Download execution ---
    def _start_downloads(self) -> None:
        if self._dl_thread is not None:
            return
        to_run = [t for t in self.tracks if t.status in (DownloadStatus.PENDING, DownloadStatus.CANCELLED)]
        if not to_run:
            QMessageBox.information(self, "Sin pendientes", "Agregá canciones primero para iniciar la descarga.")
            return
        self._launch_batch(to_run)

    def _retry_failed(self) -> None:
        if self._dl_thread is not None:
            return
        failed = [t for t in self.tracks if t.status == DownloadStatus.FAILED]
        if not failed:
            return
        for t in failed:
            t.status = DownloadStatus.PENDING
            t.progress = 0.0
            t.message = ""
            self._update_row(t)
        self._launch_batch(failed)

    def _launch_batch(self, items: list[TrackItem]) -> None:
        self.done_bar.setVisible(False)
        self.btn_start.setEnabled(False)
        self.btn_retry.setVisible(False)
        self.btn_pause.setVisible(True)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("Pausar")
        self.btn_cancel.setVisible(True)
        self.btn_cancel.setEnabled(True)
        self.status_message.emit(f"Descargando {len(items)} canciones...")

        worker = DownloadWorker(self.config, items, skip_duplicates=self.skip_dups_cb.isChecked())
        worker.track_updated.connect(self._update_row)
        worker.log_message.connect(self.append_log)
        worker.finished.connect(self._on_batch_finished)
        self._dl_thread, self._dl_worker = start_worker(worker, self)

    def _toggle_pause(self) -> None:
        if not self._dl_worker:
            return
        if self._dl_worker.engine.is_paused:
            self._dl_worker.resume()
            self.btn_pause.setText("Pausar")
            self.status_message.emit("Descargas reanudadas.")
        else:
            self._dl_worker.pause()
            self.btn_pause.setText("Reanudar")
            self.status_message.emit("Descargas en pausa.")

    def _cancel_downloads(self) -> None:
        if self._dl_worker:
            self._dl_worker.cancel()
            self.btn_cancel.setEnabled(False)
            self.append_log("Cancelando descargas en curso...")

    def _on_batch_finished(self, summary: dict) -> None:
        self._dl_thread = None
        self._dl_worker = None
        self.btn_start.setEnabled(True)
        self.btn_pause.setVisible(False)
        self.btn_pause.setText("Pausar")
        self.btn_cancel.setVisible(False)
        self._refresh_summary()

        done = summary.get("done", 0)
        skipped = summary.get("skipped", 0)
        failed = summary.get("failed", 0)
        if done > 0 or skipped > 0:
            self.done_label.setText(f"¡Listo! {done} descargadas ({skipped} omitidas). Seguí en Mi Música para exportar a rekordbox.")
            self.done_bar.setVisible(True)
        self.status_message.emit(f"Finalizado: {done} OK · {skipped} omitidas · {failed} errores")
        self.downloads_completed.emit()

    def apply_theme(self, theme: str) -> None:
        for row, track in enumerate(self.tracks):
            st_item = self.table.item(row, self.COL_STATUS)
            if st_item is not None:
                st_item.setForeground(_status_color(track.status, theme))

    def is_downloading(self) -> bool:
        return self._dl_thread is not None

    def shutdown(self) -> None:
        if self._dl_worker:
            self._dl_worker.cancel()
        if self._dl_thread:
            self._dl_thread.quit()
            self._dl_thread.wait(3000)
